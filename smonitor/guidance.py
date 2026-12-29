"""Match explicit local diagnostic guidance to saved bundle evidence."""

from __future__ import annotations

import json
from dataclasses import asdict, dataclass, field
from pathlib import Path
from typing import Any
from urllib.parse import urlsplit

from ._bundle_input import _bundle_summary, _incident_samples, _load_inputs, _mapping, _Redactions
from ._diagnostics import BundleRenderError

__all__ = ["compare_attempt_guidance", "evaluate_bundle_guidance"]

_GUIDANCE_SCHEMA = "smonitor.bundle-guidance@1"


@dataclass(frozen=True)
class _Guidance:
    code: str
    source: str
    argument: str
    action: str
    documentation: str | None = None


def _valid_documentation_link(value):
    if not isinstance(value, str) or any(
        char.isspace() or ord(char) < 32 or char == "\\" for char in value
    ):
        return False
    link = urlsplit(value)
    return link.scheme == "https" and bool(link.hostname) and link.username is None


def _visible_text(value):
    return isinstance(value, str) and value.strip() not in {"", "***"}


def _load_guidance(path):
    if path is None:
        return {}

    required = {"code", "source", "argument", "action"}
    allowed = required | {"documentation"}
    guidance = {}
    try:
        data = json.loads(Path(path).read_text(encoding="utf-8"))
        if not isinstance(data, list):
            raise ValueError
        for entry in data:
            if not isinstance(entry, dict) or not required <= entry.keys() <= allowed:
                raise ValueError
            if not all(_visible_text(entry[key]) for key in required):
                raise ValueError
            if "documentation" in entry and not _valid_documentation_link(entry["documentation"]):
                raise ValueError
            rule = _Guidance(**entry)
            key = (rule.code, rule.source, rule.argument)
            if key in guidance:
                raise ValueError
            guidance[key] = rule
    except (OSError, ValueError, RecursionError) as error:
        raise BundleRenderError("SMONITOR-BUNDLE-GUIDANCE-INVALID") from error
    return guidance


@dataclass
class _Evidence:
    event_rows: int = 0
    incident_samples: int = 0
    visible_selectors: int = 0
    matches: dict[tuple[str, str, str], set[str]] = field(default_factory=dict)

    def observe(self, event, rules, allowed_causes=()):
        extra = _mapping(event.get("extra"))
        key = (event.get("code"), event.get("source"), extra.get("argument"))
        if not all(_visible_text(part) for part in key):
            return
        self.visible_selectors += 1
        if key in rules:
            codes = self.matches.setdefault(key, set())
            cause = extra.get("cause_code")
            if isinstance(cause, str) and cause in allowed_causes:
                codes.add(cause)

    def coverage(self, *, scoped):
        counts = {
            "event_rows": self.event_rows,
            "incident_samples": self.incident_samples,
            "visible_selectors": self.visible_selectors,
        }
        if scoped:
            counts["scope"] = "correlation_id"
        return counts

    def status(self, redactions):
        selectors = {"code", "source", "correlation_id", "extra", "extra.argument"}
        if redactions.drop_extra or selectors.intersection(redactions.fields):
            return "redacted"
        if not (self.event_rows or self.incident_samples):
            return "no_evidence"
        if not self.visible_selectors:
            return "no_visible_selectors"
        return "matched" if self.matches else "no_match"


def _matching_guidance(events, guidance):
    evidence = _Evidence()
    for event in events:
        evidence.observe(event, guidance)
    matches = tuple(rule for key, rule in guidance.items() if key in evidence.matches)
    return matches, evidence.visible_selectors


def _load_guidance_bundle(bundle_path, events_path):
    try:
        bundle, events = _load_inputs(bundle_path, events_path)
        if bundle.get("schema") is not None:
            raise ValueError
    except ValueError as error:
        raise BundleRenderError("SMONITOR-BUNDLE-GUIDANCE-INPUT") from error
    return bundle, events


def _collect_evidence(inputs, redactions, rules, selections, allowed_causes=()):
    """Sanitize and route each row once, even when both attempts share a capture."""
    bundle, events = inputs
    samples = _incident_samples(_bundle_summary(bundle))
    unscoped = selections.get(None)
    for rows, is_sample in ((events, False), (samples, True)):
        for row in rows:
            event = redactions.sanitize_event(row)
            target = unscoped
            if target is None:
                correlation_id = event.get("correlation_id")
                if not isinstance(correlation_id, str):
                    continue
                target = selections.get(correlation_id)
                if target is None:
                    continue
            if is_sample:
                target.incident_samples += 1
            else:
                target.event_rows += 1
            target.observe(event, rules, allowed_causes)


def evaluate_bundle_guidance(
    bundle_path: str | Path,
    rules_path: str | Path,
    *,
    events_path: str | Path | None = None,
    correlation_id: str | None = None,
) -> dict[str, Any]:
    """Return actions from local rules that match a rich bundle's visible evidence.

    Supply a correlation ID to select one attempt after redaction. Coverage
    counts describe the selected evidence from the saved bundle.
    """
    if correlation_id is not None and not _visible_text(correlation_id):
        raise BundleRenderError("SMONITOR-BUNDLE-GUIDANCE-CORRELATION")
    inputs = _load_guidance_bundle(bundle_path, events_path)
    rules = _load_guidance(rules_path)
    evidence = _Evidence()
    _collect_evidence(inputs, _Redactions.from_bundle(inputs[0]), rules, {correlation_id: evidence})
    return {
        "schema": _GUIDANCE_SCHEMA,
        "coverage": evidence.coverage(scoped=correlation_id is not None),
        "matches": [asdict(rule) for key, rule in rules.items() if key in evidence.matches],
    }


def compare_attempt_guidance(
    bundle_path: str | Path,
    rules_path: str | Path,
    *,
    correlation_id: str,
    previous_correlation_id: str,
    previous_path: str | Path | None = None,
    events_path: str | Path | None = None,
    previous_events_path: str | Path | None = None,
    retry_check: str | None = None,
    allowed_cause_codes: tuple[str, ...] | list[str] | set[str] | frozenset[str] = (),
) -> dict[str, Any]:
    """Compare exact rule matches in two distinct attempts after combined redaction.

    Both attempts use the same capture unless previous_path is supplied.
    The caller can report an independent check as "passed" or "failed".
    Only approved extra.cause_code values from matching rows are disclosed.
    """
    if (
        not _visible_text(correlation_id)
        or not _visible_text(previous_correlation_id)
        or correlation_id == previous_correlation_id
        or (previous_path is None and previous_events_path is not None)
        or retry_check not in (None, "passed", "failed")
        or not isinstance(allowed_cause_codes, (tuple, list, set, frozenset))
        or not all(_visible_text(code) for code in allowed_cause_codes)
    ):
        raise BundleRenderError("SMONITOR-BUNDLE-GUIDANCE-COMPARISON")

    rules = _load_guidance(rules_path)
    allowed = frozenset(allowed_cause_codes)
    inputs = _load_guidance_bundle(bundle_path, events_path)
    redactions = _Redactions.from_bundle(inputs[0])
    previous, current = _Evidence(), _Evidence()
    selections = {correlation_id: current}
    if previous_path is None:
        selections[previous_correlation_id] = previous
    else:
        prior = _load_guidance_bundle(previous_path, previous_events_path)
        redactions = redactions.combine(_Redactions.from_bundle(prior[0]))
        _collect_evidence(prior, redactions, rules, {previous_correlation_id: previous}, allowed)
    _collect_evidence(inputs, redactions, rules, selections, allowed)

    matches = []
    for key, rule in rules.items():
        if key in previous.matches:
            observed = "both" if key in current.matches else "previous_only"
        elif key in current.matches:
            observed = "current_only"
        else:
            continue
        matches.append(
            {
                "rule": asdict(rule),
                "observed": observed,
                "cause_codes": {
                    "previous": sorted(previous.matches.get(key, ())),
                    "current": sorted(current.matches.get(key, ())),
                },
            }
        )
    return {
        "schema": "smonitor.attempt-guidance@1",
        "retry_check": retry_check or "not_provided",
        "coverage": {
            name: evidence.coverage(scoped=True) | {"status": evidence.status(redactions)}
            for name, evidence in (("previous", previous), ("current", current))
        },
        "matches": matches,
    }
