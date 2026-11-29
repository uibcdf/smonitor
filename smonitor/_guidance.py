"""Match explicit local diagnostic guidance to saved bundle evidence."""

from __future__ import annotations

import json
from dataclasses import asdict, dataclass
from itertools import chain
from pathlib import Path
from urllib.parse import urlsplit

from ._bundle_input import _bundle_summary, _incident_samples, _load_inputs, _mapping, _Redactions
from ._diagnostics import BundleRenderError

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


def _matching_guidance(events, guidance):
    matches = set()
    visible_selectors = 0
    for event in events:
        key = (event.get("code"), event.get("source"), _mapping(event.get("extra")).get("argument"))
        if all(_visible_text(part) for part in key):
            visible_selectors += 1
            if key in guidance:
                matches.add(key)
    return tuple(rule for key, rule in guidance.items() if key in matches), visible_selectors


def evaluate_bundle_guidance(bundle_path, rules_path, *, events_path=None):
    """Return actions from the supplied rules that match a rich bundle's visible evidence."""
    try:
        bundle, events = _load_inputs(bundle_path, events_path)
        if bundle.get("schema") is not None:
            raise ValueError
    except ValueError as error:
        raise BundleRenderError("SMONITOR-BUNDLE-GUIDANCE-INPUT") from error

    rules = _load_guidance(rules_path)
    samples = list(_incident_samples(_bundle_summary(bundle)))
    redactions = _Redactions.from_bundle(bundle)
    rows = map(redactions.sanitize_event, chain(events, samples))
    matches, visible_selectors = _matching_guidance(rows, rules)
    return {
        "schema": _GUIDANCE_SCHEMA,
        "coverage": {
            "event_rows": len(events),
            "incident_samples": len(samples),
            "visible_selectors": visible_selectors,
        },
        "matches": [asdict(rule) for rule in matches],
    }
