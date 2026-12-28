"""Summaries of retained events and profiling snapshots, independent of dispatch."""

from collections import deque
from heapq import nsmallest
from typing import Any, Dict, List, Optional

from .levels import _level_value


def top_items(mapping: Dict[str, int], limit: int = 5) -> List[Dict[str, Any]]:
    if not mapping:
        return []
    ordered = nsmallest(limit, mapping.items(), key=lambda item: (-item[1], item[0]))
    return [{"key": key, "count": count} for key, count in ordered]


def most_expensive(timings: dict) -> list[dict]:
    if not timings:
        return []
    keys = nsmallest(5, timings, key=lambda key: (-timings[key]["p95_ms"], key))
    return [{"key": key, **timings[key]} for key in keys]


def group_timings(timings_summary: dict, timeline: list[dict]) -> tuple[dict, dict]:
    if not timings_summary and not timeline:
        return {}, {}
    # Module percentiles are maxima of per-series values. Tags use timeline samples.
    timings_by_module: Dict[str, Dict[str, float]] = {}
    for key, summary in timings_summary.items():
        module = key.rsplit(".", 1)[0] if "." in key else key
        mod = timings_by_module.setdefault(
            module,
            {"count": 0, "sample_count": 0, "p50_ms": 0.0, "p95_ms": 0.0, "max_ms": 0.0},
        )
        mod["count"] += summary["count"]
        mod["sample_count"] += summary["sample_count"]
        mod["p50_ms"] = max(mod["p50_ms"], summary["p50_ms"])
        mod["p95_ms"] = max(mod["p95_ms"], summary["p95_ms"])
        mod["max_ms"] = max(mod["max_ms"], summary["max_ms"])

    timings_by_tag: Dict[str, Dict[str, float]] = {}
    durations_by_tag: Dict[str, List[float]] = {}
    for entry in timeline:
        if "duration_ms" not in entry:
            continue
        for tag in entry.get("tags", []) or []:
            durations_by_tag.setdefault(tag, []).append(entry["duration_ms"])

    for tag, values in durations_by_tag.items():
        values_sorted = sorted(values)
        n = len(values_sorted)
        timings_by_tag[tag] = {
            "count": n,
            "p50_ms": values_sorted[int(0.5 * (n - 1))],
            "p95_ms": values_sorted[int(0.95 * (n - 1))],
            "max_ms": max(values_sorted),
        }

    return timings_by_module, timings_by_tag


def summarize_events(retained_events: list[dict]) -> dict:
    """Count each retained event once and bound the three recent incident lists."""
    events_by_code: Dict[str, int] = {}
    events_by_category: Dict[str, int] = {}
    events_by_fingerprint: Dict[str, int] = {}
    # Uncoded log lines from one source share a fingerprint regardless of
    # message. Keep their counts but exclude them from recurrent incidents.
    code_by_fingerprint: Dict[str, Optional[str]] = {}
    events_by_source: Dict[str, int] = {}
    events_by_resource: Dict[str, int] = {}
    slow_signals_recent = deque(maxlen=10)
    blocking_incidents = deque(maxlen=10)
    actionable_incidents = deque(maxlen=10)
    error_level = _level_value("ERROR")
    for event in retained_events:
        if _level_value(event.get("level")) >= error_level:
            blocking_incidents.append(event)
        code = event.get("code")
        if code:
            key = str(code)
            events_by_code[key] = events_by_code.get(key, 0) + 1
        category = event.get("category")
        if category:
            key = str(category)
            events_by_category[key] = events_by_category.get(key, 0) + 1
        fingerprint = event.get("fingerprint")
        if fingerprint:
            key = str(fingerprint)
            events_by_fingerprint[key] = events_by_fingerprint.get(key, 0) + 1
            if code_by_fingerprint.get(key) is None:
                code_by_fingerprint[key] = str(code) if code else None
        source = event.get("source")
        if source:
            key = str(source)
            events_by_source[key] = events_by_source.get(key, 0) + 1
        extra = event.get("extra") or {}
        if not isinstance(extra, dict):
            extra = {}
        if extra.get("recommended_action"):
            actionable_incidents.append(event)
        resource = extra.get("resource")
        if resource:
            key = str(resource)
            events_by_resource[key] = events_by_resource.get(key, 0) + 1
        if code == "SMONITOR-SIGNAL-SLOW":
            slow_signals_recent.append(
                {
                    "timestamp": event.get("timestamp"),
                    "source": event.get("source"),
                    "duration_ms": extra.get("duration_ms"),
                    "threshold_ms": extra.get("threshold_ms"),
                    "signal_tags": extra.get("signal_tags") or event.get("tags"),
                }
            )

    top_fingerprints = [
        {**item, "code": code_by_fingerprint.get(item["key"])}
        for item in top_items(events_by_fingerprint)
    ]
    return {
        "events_by_code": events_by_code,
        "events_by_category": events_by_category,
        "events_by_fingerprint": events_by_fingerprint,
        "events_by_source": events_by_source,
        "events_by_resource": events_by_resource,
        "slow_signals_recent": list(slow_signals_recent),
        "top_codes": top_items(events_by_code),
        "top_sources": top_items(events_by_source),
        "top_fingerprints": top_fingerprints,
        "most_noisy_resources": top_items(events_by_resource),
        "blocking_incidents": list(blocking_incidents),
        "actionable_incidents": list(actionable_incidents),
        "recurrent_incidents": [
            item for item in top_fingerprints if item["count"] > 1 and item["code"]
        ],
    }
