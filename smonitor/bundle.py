from __future__ import annotations

import json
import re
import sys
from collections import Counter
from copy import deepcopy
from dataclasses import asdict
from datetime import datetime, timezone
from itertools import islice
from pathlib import Path
from typing import Any, Dict, Iterable, Optional

import smonitor
from smonitor._diagnostics import CODES as INTERNAL_CODES
from smonitor._diagnostics import AtomicBundleError, BundleComparisonError
from smonitor.config import load_project_config
from smonitor.core.manager import _DEFERRED_SUMMARY_CODES, get_manager
from smonitor.core.snapshots import detach_report, snapshot

_IDENTITY_BUNDLE_SCHEMA_PREFIX = "smonitor.identity-bundle"
_IDENTITY_BUNDLE_SCHEMA = f"{_IDENTITY_BUNDLE_SCHEMA_PREFIX}@1"
_SENTINEL_SNAPSHOT_SCHEMA_PREFIX = "smonitor.sentinel-snapshot"
_SENTINEL_SNAPSHOT_SCHEMA = f"{_SENTINEL_SNAPSHOT_SCHEMA_PREFIX}@1"
_SENTINEL_RECEIPT_SCHEMA = f"{_SENTINEL_SNAPSHOT_SCHEMA_PREFIX}-receipt@1"
_IDENTITY_COMPARISON_SCHEMA = "smonitor.identity-bundle-comparison@1"
_IDENTITY_CORRELATION_SCOPE = "correlation_id"
_IDENTITY_COVERAGE_COUNTS = (
    "retained_events",
    "selected_events",
    "limit",
    "omitted_before_selection",
    "codes_omitted",
)
_IDENTITY_BUNDLE_MAX_EVENTS = 100
_IDENTITY_BUNDLE_MAX_CODES = 128
_IDENTITY_CODE = re.compile(r"[A-Z][A-Z0-9-]{0,63}\Z")
_IDENTITY_FINGERPRINT = re.compile(r"[0-9a-f]{16}\Z")
_IDENTITY_LEVELS = frozenset({"DEBUG", "INFO", "WARNING", "ERROR", "CRITICAL"})
_HUMAN_SUMMARY_EXTRA_FIELDS = {"hint", "next_step", "recommended_action"}
_EVENT_RANKINGS = {
    "source": ("top_sources",),
    "code": ("top_codes",),
    "category": (),
    "fingerprint": ("top_fingerprints", "recurrent_incidents"),
}
# These summaries also project some event fields outside the event's `extra`.
_REPORT_SUMMARY_BASE_FIELDS = {
    "coalesced_warnings": {
        "code",
        "source",
        "message",
        "last_message",
        "suppressed_count",
        "total_occurrences",
    },
    "slow_signals_recent": {"source", "timestamp"},
    "duplicate_summaries": None,
}
_IDENTITY_OMISSIONS = (
    "smonitor_version",
    "python",
    "argv",
    "platform",
    "runtime",
    "config",
    "project_config",
    "policy",
    "codes",
    "internal_codes",
    "signals",
    "providers",
    "report",
    "triage",
    "redactions",
    "event_messages",
    "event_source",
    "event_extra",
    "event_context",
    "event_human_summary",
)


def _parse_since(since: Optional[str]) -> Optional[datetime]:
    if not since:
        return None
    try:
        return datetime.fromisoformat(since)
    except ValueError:
        return None


def _redact_path(data: Dict[str, Any], path: str, *, replacement: str | None = "***") -> None:
    parts = path.split(".")
    current = data
    for part in parts[:-1]:
        child = current.get(part)
        if not isinstance(child, dict):
            return
        # Own each dictionary on the changed path before writing into it.
        child = dict(child)
        current[part] = child
        current = child
    if parts[-1] in current:
        current[parts[-1]] = replacement


def _sanitize_event(
    event: Dict[str, Any],
    *,
    drop_extra: bool,
    drop_context: bool,
    redact_fields: tuple[str, ...],
) -> Dict[str, Any]:
    sanitized = dict(event)
    if drop_extra:
        sanitized.pop("extra", None)
    if drop_context:
        sanitized.pop("context", None)
    if drop_extra or "extra" in redact_fields:
        for field in _HUMAN_SUMMARY_EXTRA_FIELDS:
            _redact_path(sanitized, f"human_summary.{field}", replacement=None)
    code = event.get("code")
    deferred = isinstance(code, str) and code in _DEFERRED_SUMMARY_CODES
    if code == "SMONITOR-SIGNAL-SLOW" and (
        "tags" in redact_fields or "extra.signal_tags" in redact_fields
    ):
        # The signal decorator writes the same tags at both paths.
        _redact_path(sanitized, "tags")
        _redact_path(sanitized, "extra.signal_tags")
    for field in redact_fields:
        _redact_path(sanitized, field)
        if deferred and field in {"level", "code", "message", "source", "fingerprint"}:
            # Flushing an aggregate emits another event with the original fields in extra.
            _redact_path(sanitized, f"extra.{field}")
            if field == "message":
                _redact_path(sanitized, "extra.last_message")
        if field in {"level", "code", "message", "source"}:
            _redact_path(sanitized, f"human_summary.{field}")
        elif field.startswith("extra."):
            summary_field = field.removeprefix("extra.")
            if summary_field.split(".", 1)[0] in _HUMAN_SUMMARY_EXTRA_FIELDS:
                _redact_path(sanitized, f"human_summary.{summary_field}")
    return sanitized


def _sanitize_report(
    report: Dict[str, Any],
    *,
    drop_extra: bool,
    drop_context: bool,
    redact_fields: tuple[str, ...],
) -> None:
    for field in redact_fields:
        if field == "profiling_meta" or field.startswith("profiling_meta."):
            _redact_path(report, field)

    for key in ("blocking_incidents", "actionable_incidents"):
        report[key] = [
            _sanitize_event(
                event,
                drop_extra=drop_extra,
                drop_context=drop_context,
                redact_fields=redact_fields,
            )
            for event in report[key]
        ]

    # A masked key would merge distinct buckets. Omit just that breakdown.
    for dimension, rankings in _EVENT_RANKINGS.items():
        if dimension in redact_fields:
            report[f"events_by_{dimension}"] = {}
            for key in rankings:
                report[key] = []
    if "code" in redact_fields:
        for key in _EVENT_RANKINGS["fingerprint"]:
            for row in report[key]:
                if row.get("code") is not None:
                    row["code"] = "***"

    omit_extra = drop_extra or "extra" in redact_fields
    if omit_extra or any(
        field == "extra.resource" or field.startswith("extra.resource.") for field in redact_fields
    ):
        # The resource itself would still be visible as a key or ranking label.
        report["events_by_resource"] = {}
        report["most_noisy_resources"] = []

    for key, base_fields in _REPORT_SUMMARY_BASE_FIELDS.items():
        rows = []
        for summary in report[key]:
            row = dict(summary)
            if omit_extra and base_fields is not None:
                row = {field: value for field, value in row.items() if field in base_fields}
            for field in redact_fields:
                projected_field = field.removeprefix("extra.")
                _redact_path(row, projected_field)
                if projected_field == "message":
                    _redact_path(row, "last_message")
                elif projected_field == "tags" and key == "slow_signals_recent":
                    _redact_path(row, "signal_tags")
            rows.append(row)
        report[key] = rows


def _load_bundle(path: str | Path) -> Dict[str, Any]:
    bundle = json.loads(Path(path).read_text(encoding="utf-8"))
    if not isinstance(bundle, dict):
        raise BundleComparisonError()
    return bundle


def _counter_delta(current: Dict[str, int], previous: Dict[str, int]) -> Dict[str, Dict[str, int]]:
    keys = sorted(set(current) | set(previous))
    delta: Dict[str, Dict[str, int]] = {}
    for key in keys:
        before = int(previous.get(key, 0))
        after = int(current.get(key, 0))
        delta[key] = {"before": before, "after": after, "delta": after - before}
    return delta


def _identity_deltas(current_fp, previous_fp, current_codes, previous_codes):
    current_fp_keys = set(current_fp)
    previous_fp_keys = set(previous_fp)
    return {
        "new_fingerprints": sorted(current_fp_keys - previous_fp_keys),
        "disappeared_fingerprints": sorted(previous_fp_keys - current_fp_keys),
        "recurrent_fingerprints": sorted(current_fp_keys & previous_fp_keys),
        "fingerprint_delta": _counter_delta(current_fp, previous_fp),
        "code_delta": _counter_delta(current_codes, previous_codes),
    }


def _identity_observations(bundle):
    events = bundle.get("events")
    coverage = bundle.get("coverage")
    if not isinstance(events, list) or not isinstance(coverage, dict):
        raise BundleComparisonError()
    correlation_scoped = "scope" in coverage
    if correlation_scoped and coverage["scope"] != _IDENTITY_CORRELATION_SCOPE:
        raise BundleComparisonError()

    counts = {key: coverage.get(key) for key in _IDENTITY_COVERAGE_COUNTS}
    if any(type(value) is not int or value < 0 for value in counts.values()):
        raise BundleComparisonError()
    retained, selected, limit = (
        counts["retained_events"],
        counts["selected_events"],
        counts["limit"],
    )
    if (
        limit > _IDENTITY_BUNDLE_MAX_EVENTS
        or selected != len(events)
        or selected != min(retained, limit)
        or counts["omitted_before_selection"] != retained - selected
        or coverage.get("history_complete") is not False
        or coverage.get("pending_summaries_flushed") is not False
    ):
        raise BundleComparisonError()

    fingerprints: Counter[str] = Counter()
    codes: Counter[str] = Counter()
    for event in events:
        if not isinstance(event, dict) or not {"level", "fingerprint", "code"} <= event.keys():
            raise BundleComparisonError()
        level = event["level"]
        if level is not None and (type(level) is not str or level not in _IDENTITY_LEVELS):
            raise BundleComparisonError()
        for key, pattern, tally in (
            ("fingerprint", _IDENTITY_FINGERPRINT, fingerprints),
            ("code", _IDENTITY_CODE, codes),
        ):
            value = event[key]
            if value is None:
                continue
            if type(value) is not str or pattern.fullmatch(value) is None:
                raise BundleComparisonError()
            tally[value] += 1

    if counts["codes_omitted"] != selected - sum(codes.values()):
        raise BundleComparisonError()
    observed_coverage = {
        **counts,
        "fingerprints_omitted": selected - sum(fingerprints.values()),
        "history_complete": False,
        "pending_summaries_flushed": False,
    }
    if correlation_scoped:
        observed_coverage["scope"] = _IDENTITY_CORRELATION_SCOPE
    return observed_coverage, fingerprints, codes


def compare_bundles(current_path: str | Path, previous_path: str | Path) -> Dict[str, Any]:
    """Compare triage summaries or selected identities from two support bundles."""
    current = _load_bundle(current_path)
    previous = _load_bundle(previous_path)
    schemas = (current.get("schema"), previous.get("schema"))
    if any(
        isinstance(schema, str) and schema.startswith(_SENTINEL_SNAPSHOT_SCHEMA_PREFIX)
        for schema in schemas
    ):
        raise BundleComparisonError()
    if any(
        isinstance(schema, str) and schema.startswith(_IDENTITY_BUNDLE_SCHEMA_PREFIX)
        for schema in schemas
    ):
        if schemas != (_IDENTITY_BUNDLE_SCHEMA, _IDENTITY_BUNDLE_SCHEMA):
            raise BundleComparisonError()
        current_coverage, current_fp, current_codes = _identity_observations(current)
        previous_coverage, previous_fp, previous_codes = _identity_observations(previous)
        return {
            "schema": _IDENTITY_COMPARISON_SCHEMA,
            "coverage": {"previous": previous_coverage, "current": current_coverage},
            **_identity_deltas(current_fp, previous_fp, current_codes, previous_codes),
        }

    from ._bundle_input import _Redactions

    # Older writers can retain labels in counts. Honor the stricter input on
    # both sides so withholding a dimension cannot look like a disappearance.
    policy = _Redactions.from_bundle(current).combine(_Redactions.from_bundle(previous))
    hidden = sorted({"code", "fingerprint"}.intersection(policy.fields))
    previous_triage = previous.get("triage", {}) or {}
    current_triage = current.get("triage", {}) or {}

    def counts(triage, field):
        if field in hidden:
            return {}
        return triage.get(f"events_by_{field}") or {}

    return {
        "current_bundle": str(current_path),
        "previous_bundle": str(previous_path),
        **({"redacted_fields": hidden} if hidden else {}),
        **_identity_deltas(
            counts(current_triage, "fingerprint"),
            counts(previous_triage, "fingerprint"),
            counts(current_triage, "code"),
            counts(previous_triage, "code"),
        ),
        "slow_signal_delta": {
            "before": len(previous_triage.get("slow_signals_recent", []) or []),
            "after": len(current_triage.get("slow_signals_recent", []) or []),
            "delta": len(current_triage.get("slow_signals_recent", []) or [])
            - len(previous_triage.get("slow_signals_recent", []) or []),
        },
    }


def _format_identity_comparison_markdown(diff):
    lines = [
        "# SMonitor Identity Bundle Comparison",
        "",
        "Counts describe the selected retained events in each capture.",
        "Earlier filtering and pending summaries can limit coverage.",
        "",
        "## Coverage",
        "",
        "| Capture | Selected | Retained | Limit | Unselected | Codes omitted | Fingerprints omitted |",
        "| --- | ---: | ---: | ---: | ---: | ---: | ---: |",
    ]
    for capture in ("previous", "current"):
        coverage = diff["coverage"][capture]
        label = (
            f"{capture} (correlation ID)"
            if coverage.get("scope") == _IDENTITY_CORRELATION_SCOPE
            else capture
        )
        lines.append(
            f"| {label} | {coverage['selected_events']} | {coverage['retained_events']} | "
            f"{coverage['limit']} | {coverage['omitted_before_selection']} | "
            f"{coverage['codes_omitted']} | {coverage['fingerprints_omitted']} |"
        )
    for heading, key in (
        ("Observed codes", "code_delta"),
        ("Observed fingerprints", "fingerprint_delta"),
    ):
        lines.extend(["", f"## {heading}", ""])
        rows = diff[key]
        if not rows:
            lines.append("None observed.")
            continue
        lines.extend(["| Identity | Previous | Current | Change |", "| --- | ---: | ---: | ---: |"])
        lines.extend(
            f"| `{identity}` | {row['before']} | {row['after']} | {row['delta']:+d} |"
            for identity, row in rows.items()
        )
    return "\n".join(lines)


def format_bundle_comparison_markdown(diff: Dict[str, Any]) -> str:
    if diff.get("schema") == _IDENTITY_COMPARISON_SCHEMA:
        return _format_identity_comparison_markdown(diff)

    hidden = diff.get("redacted_fields", [])
    lines = [
        "# SMonitor Bundle Comparison",
        "",
        f"- current: `{diff['current_bundle']}`",
        f"- previous: `{diff['previous_bundle']}`",
        "",
        "## Fingerprints",
    ]
    if "fingerprint" in hidden:
        lines.append("- redacted")
    else:
        lines.extend(
            [
                f"- new: {len(diff['new_fingerprints'])}",
                f"- disappeared: {len(diff['disappeared_fingerprints'])}",
                f"- recurrent: {len(diff['recurrent_fingerprints'])}",
            ]
        )
    lines.extend(["", "## Code delta"])
    if "code" in hidden:
        lines.append("- redacted")
    else:
        changes = [
            f"- `{key}`: {row['before']} -> {row['after']} ({row['delta']:+d})"
            for key, row in diff.get("code_delta", {}).items()
            if row["delta"] != 0
        ]
        lines.extend(changes or ["- no code-count changes"])
    lines.extend(
        [
            "",
            "## Slow-signal delta",
            (
                f"- {diff['slow_signal_delta']['before']} -> {diff['slow_signal_delta']['after']} "
                f"({diff['slow_signal_delta']['delta']:+d})"
            ),
        ]
    )
    return "\n".join(lines)


def collect_bundle(
    *,
    project_config: Optional[Dict[str, Any]] = None,
    include_events: bool = True,
    max_events: Optional[int] = None,
    since: Optional[str] = None,
    drop_extra: bool = False,
    drop_context: bool = False,
    redact_fields: Optional[Iterable[str]] = None,
) -> Dict[str, Any]:
    import platform

    manager = get_manager()
    # Flush without copying discarded return values before redaction.
    manager._flush_coalesced_warnings()
    manager._flush_duplicate_summaries()
    cfg = asdict(manager.config)
    report, retained_events = manager._report_and_events()
    since_dt = _parse_since(since)
    fields = tuple(redact_fields or ())
    if drop_extra or drop_context or fields:
        _sanitize_report(
            report, drop_extra=drop_extra, drop_context=drop_context, redact_fields=fields
        )
    events = retained_events if include_events else []
    if include_events and max_events is not None:
        events = events[-max_events:] if max_events > 0 else []
    if since_dt:
        filtered = []
        for event in events:
            timestamp = event.get("timestamp")
            try:
                evt_dt = datetime.fromisoformat(timestamp) if isinstance(timestamp, str) else None
            except ValueError:
                evt_dt = None
            if evt_dt and evt_dt >= since_dt:
                filtered.append(event)
        events = filtered
    if include_events and (drop_extra or drop_context or fields):
        events = [
            _sanitize_event(
                event,
                drop_extra=drop_extra,
                drop_context=drop_context,
                redact_fields=fields,
            )
            for event in events
        ]
    # Select and redact first. Copy a shared incident payload only once.
    memo = {}
    detach_report(report, memo)
    events = snapshot(events, memo)
    data = {
        "generated_at": datetime.now(timezone.utc).isoformat(),
        "smonitor_version": getattr(smonitor, "__version__", "0.0.0+unknown"),
        "python": {
            "version": platform.python_version(),
            "implementation": platform.python_implementation(),
        },
        "platform": {
            "system": platform.system(),
            "release": platform.release(),
            "machine": platform.machine(),
        },
        "argv": list(sys.argv),
        "runtime": manager.get_runtime_identifiers(),
        "config": cfg,
        "policy": {
            "routes": snapshot(manager._policy.get_routes()),
            "filters": manager._policy.get_filters(),
        },
        "codes": snapshot(manager.get_codes()),
        "internal_codes": deepcopy(INTERNAL_CODES),
        "signals": snapshot(manager.get_signals()),
        "providers": {
            identity: {
                "package_root": record["package_root"],
                "codes": sorted(record["codes"]),
                "signals": sorted(record["signals"]),
            }
            for identity, record in manager.get_providers().items()
        },
        "report": report,
        "triage": {
            "events_by_code": report.get("events_by_code", {}),
            "events_by_category": report.get("events_by_category", {}),
            "events_by_fingerprint": report.get("events_by_fingerprint", {}),
            "events_by_source": report.get("events_by_source", {}),
            "events_by_resource": report.get("events_by_resource", {}),
            "slow_signals_recent": report.get("slow_signals_recent", []),
            "coalesced_warnings": report.get("coalesced_warnings", []),
            "duplicate_summaries": report.get("duplicate_summaries", []),
            "top_codes": report.get("top_codes", []),
            "top_sources": report.get("top_sources", []),
            "top_fingerprints": report.get("top_fingerprints", []),
            "most_noisy_resources": report.get("most_noisy_resources", []),
            "most_expensive_entries": report.get("most_expensive_entries", []),
            "most_expensive_tags": report.get("most_expensive_tags", []),
            "blocking_incidents": report.get("blocking_incidents", []),
            "actionable_incidents": report.get("actionable_incidents", []),
            "recurrent_incidents": report.get("recurrent_incidents", []),
        },
        "events": events,
        "redactions": {
            "drop_extra": drop_extra,
            "drop_context": drop_context,
            "redact_fields": list(fields),
            "since": since,
        },
    }
    if project_config is not None:
        data["project_config"] = snapshot(project_config)
    return data


def collect_identity_bundle(
    *,
    max_events: int = _IDENTITY_BUNDLE_MAX_EVENTS,
    allowed_codes: Iterable[str] = (),
    correlation_id: Optional[str] = None,
) -> Dict[str, Any]:
    """Collect a bounded, nonemitting snapshot of retained event identities.

    This is an opt-in narrow support artifact, not a redaction of a rich bundle.
    Only caller-approved code identifiers may appear as strings from events.
    A correlation ID selects matching retained events before the event limit.
    Retention, filtering, and pending summaries can make history incomplete.
    """
    if correlation_id is not None and type(correlation_id) is not str:
        raise ValueError(INTERNAL_CODES["SMONITOR-BUNDLE-CORRELATION-INVALID"]["message"])
    if type(max_events) is not int or max_events < 0 or type(allowed_codes) is str:
        raise ValueError(INTERNAL_CODES["SMONITOR-BUNDLE-SELECTION-INVALID"]["message"])
    try:
        codes = list(islice(allowed_codes, _IDENTITY_BUNDLE_MAX_CODES + 1))
    except TypeError as exc:
        raise ValueError(INTERNAL_CODES["SMONITOR-BUNDLE-SELECTION-INVALID"]["message"]) from exc
    if len(codes) > _IDENTITY_BUNDLE_MAX_CODES or any(
        type(code) is not str or _IDENTITY_CODE.fullmatch(code) is None for code in codes
    ):
        raise ValueError(INTERNAL_CODES["SMONITOR-BUNDLE-SELECTION-INVALID"]["message"])

    approved = set(codes)
    limit = min(max_events, _IDENTITY_BUNDLE_MAX_EVENTS)
    manager = get_manager()
    if correlation_id is None:
        selected, retained_count = manager._retained_event_window(limit)
    else:
        retained, _ = manager._retained_event_window()
        retained = [
            event
            for event in retained
            if type(event_id := event.get("correlation_id")) is str and event_id == correlation_id
        ]
        retained_count = len(retained)
        selected = retained[-limit:] if limit else []
    events = []
    for event in selected:
        level = event.get("level")
        fingerprint = event.get("fingerprint")
        code = event.get("code")
        events.append(
            {
                "level": level if type(level) is str and level in _IDENTITY_LEVELS else None,
                "fingerprint": (
                    fingerprint
                    if type(fingerprint) is str and _IDENTITY_FINGERPRINT.fullmatch(fingerprint)
                    else None
                ),
                "code": code if type(code) is str and code in approved else None,
            }
        )

    coverage: Dict[str, Any] = {
        "retained_events": retained_count,
        "selected_events": len(events),
        "limit": limit,
        "omitted_before_selection": retained_count - len(events),
        "codes_omitted": sum(event["code"] is None for event in events),
        "history_complete": False,
        "pending_summaries_flushed": False,
    }
    if correlation_id is not None:
        coverage["scope"] = _IDENTITY_CORRELATION_SCOPE
    return {
        "schema": _IDENTITY_BUNDLE_SCHEMA,
        "generated_at": datetime.now(timezone.utc).isoformat(),
        "producer": "smonitor",
        "coverage": coverage,
        "events": events,
        "omitted": list(_IDENTITY_OMISSIONS),
    }


def export_identity_bundle(
    path: str | Path,
    *,
    max_events: int = _IDENTITY_BUNDLE_MAX_EVENTS,
    allowed_codes: Iterable[str] = (),
    correlation_id: Optional[str] = None,
    force: bool = False,
) -> Path:
    """Write one identity bundle JSON file without loading project configuration."""
    path = Path(path)
    if path.exists() and not force:
        raise FileExistsError(path)
    bundle = collect_identity_bundle(
        max_events=max_events, allowed_codes=allowed_codes, correlation_id=correlation_id
    )
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(bundle, ensure_ascii=False, indent=2), encoding="utf-8")
    return path


def _write_atomic(path: Path, payload: bytes, *, force: bool) -> None:
    from os import fsync
    from tempfile import NamedTemporaryFile

    temporary = None
    try:
        with NamedTemporaryFile(dir=path.parent, prefix=".incoming-", delete=False) as stream:
            temporary = Path(stream.name)
            stream.write(payload)
            stream.flush()
            fsync(stream.fileno())
        if force:
            temporary.replace(path)
        else:
            path.hardlink_to(temporary)
    finally:
        if temporary is not None:
            temporary.unlink(missing_ok=True)


def write_bundle(
    path: Path,
    *,
    project_config: Optional[Dict[str, Any]] = None,
    include_events: bool = True,
    max_events: Optional[int] = None,
    since: Optional[str] = None,
    drop_extra: bool = False,
    drop_context: bool = False,
    redact_fields: Optional[Iterable[str]] = None,
    force: bool = False,
    append_events: bool = False,
    atomic: bool = False,
) -> Path:
    path = Path(path)
    single_file = path.suffix in {".json", ".jsonl"}
    if atomic and (not single_file or append_events):
        raise AtomicBundleError("SMONITOR-BUNDLE-ATOMIC-INPUT")
    if path.exists() and not force:
        raise FileExistsError(f"{path} already exists")
    bundle = collect_bundle(
        project_config=project_config,
        include_events=include_events,
        max_events=max_events,
        since=since,
        drop_extra=drop_extra,
        drop_context=drop_context,
        redact_fields=redact_fields,
    )
    if single_file:
        path.parent.mkdir(parents=True, exist_ok=True)
        payload = json.dumps(bundle, ensure_ascii=False, indent=2, default=str)
        if atomic:
            _write_atomic(path, payload.encode("utf-8"), force=force)
        else:
            path.write_text(payload, encoding="utf-8")
        return path

    path.mkdir(parents=True, exist_ok=True)
    events = bundle["events"]
    bundle["events"] = []
    bundle_path = path / "bundle.json"
    bundle_path.write_text(
        json.dumps(bundle, ensure_ascii=False, indent=2, default=str), encoding="utf-8"
    )
    if include_events:
        events_path = path / "events.jsonl"
        mode = "a" if append_events else "w"
        with events_path.open(mode, encoding="utf-8") as fh:
            for event in events:
                fh.write(json.dumps(event, ensure_ascii=False, default=str) + "\n")
    return path


def export_bundle(
    path: str | Path,
    *,
    include_events: bool = True,
    max_events: Optional[int] = None,
    since: Optional[str] = None,
    drop_extra: bool = False,
    drop_context: bool = False,
    redact_fields: Optional[Iterable[str]] = None,
    force: bool = False,
    append_events: bool = False,
    config_base: Optional[Path] = None,
    atomic: bool = False,
) -> Path:
    project_config = load_project_config(config_base or Path.cwd())
    return write_bundle(
        Path(path),
        project_config=project_config,
        include_events=include_events,
        max_events=max_events,
        since=since,
        drop_extra=drop_extra,
        drop_context=drop_context,
        redact_fields=redact_fields,
        force=force,
        append_events=append_events,
        atomic=atomic,
    )
