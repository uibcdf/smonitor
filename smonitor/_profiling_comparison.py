"""Compare saved P95 timings and their sample evidence."""

from __future__ import annotations

from sys import float_info
from typing import TypedDict

from ._bundle_input import _count, _load_inputs, _mapping, _Redactions
from ._diagnostics import BundleComparisonError, BundleRenderError, ProfilingComparisonError

_PROFILING_COMPARISON_SCHEMA = "smonitor.profiling-comparison@1"
_P95_TAIL_SAMPLE_COUNT = 20


class _TimingObservation(TypedDict):
    p95_ms: int | float | None
    sample_count: int | None
    count: int | None


class _TimingComparison(TypedDict):
    name: str
    previous: _TimingObservation
    current: _TimingObservation
    delta_ms: int | float | None
    evidence: str


def _hide_profiling_names(redactions):
    return "source" in redactions.fields or "human_summary.source" in redactions.fields


def _nonnegative_duration(value):
    return value if type(value) in (int, float) and 0 <= value <= float_info.max else None


def _p95(timing):
    return _nonnegative_duration(_mapping(timing).get("p95_ms"))


def _sample_counts(timing):
    timing = _mapping(timing)
    recorded = _count(timing.get("count"))
    sampled = _count(timing.get("sample_count"))
    if recorded is None or (sampled is not None and sampled > recorded):
        sampled = None
    return sampled, recorded


def _timing_observation(timing) -> _TimingObservation:
    sampled, recorded = _sample_counts(timing)
    return {"p95_ms": _p95(timing), "sample_count": sampled, "count": recorded}


def _sample_evidence(before, after, delta):
    if delta is None:
        return "unpaired_p95"
    if before is None or after is None:
        return "sample_counts_unavailable"
    if min(before, after) < _P95_TAIL_SAMPLE_COUNT:
        return "limited_samples"
    return "sample_counts_reported"


def _compare_timing(name, current, previous) -> _TimingComparison | None:
    previous_observation = _timing_observation(previous)
    current_observation = _timing_observation(current)
    before, after = previous_observation["p95_ms"], current_observation["p95_ms"]
    if before is None and after is None:
        return None
    delta = after - before if before is not None and after is not None else None
    return {
        "name": name,
        "previous": previous_observation,
        "current": current_observation,
        "delta_ms": delta,
        "evidence": _sample_evidence(
            previous_observation["sample_count"], current_observation["sample_count"], delta
        ),
    }


def _timing_comparisons(current_report, previous_report) -> list[_TimingComparison]:
    current = _mapping(current_report.get("timings"))
    previous = _mapping(previous_report.get("timings"))
    entries = [
        entry
        for name in current.keys() | previous.keys()
        if name and name != "***"
        if (entry := _compare_timing(name, current.get(name), previous.get(name))) is not None
    ]
    entries.sort(
        key=lambda entry: (
            entry["current"]["p95_ms"] is None,
            -(entry["current"]["p95_ms"] or 0),
            -(entry["previous"]["p95_ms"] or 0),
            entry["name"],
        )
    )
    return entries


def _load_profiling_inputs(current_path, previous_path):
    try:
        current, _ = _load_inputs(current_path, None)
        previous, _ = _load_inputs(previous_path, None)
    except (BundleComparisonError, BundleRenderError) as error:
        raise ProfilingComparisonError() from error

    redactions = _Redactions.from_bundle(current).combine(_Redactions.from_bundle(previous))
    return current["report"], previous["report"], redactions


def _compare_profiling(current_path, previous_path):
    current, previous, redactions = _load_profiling_inputs(current_path, previous_path)
    if _hide_profiling_names(redactions):
        return {"schema": _PROFILING_COMPARISON_SCHEMA, "status": "redacted", "entries": []}
    entries = _timing_comparisons(current, previous)
    return {
        "schema": _PROFILING_COMPARISON_SCHEMA,
        "status": "available" if entries else "no_timings",
        "entries": entries,
    }
