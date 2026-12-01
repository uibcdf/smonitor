"""Compare saved P95 timings and their sample evidence."""

from __future__ import annotations

from sys import float_info
from typing import NotRequired, TypedDict

from ._bundle_input import _count, _load_inputs, _mapping, _Redactions
from ._diagnostics import BundleComparisonError, BundleRenderError, ProfilingComparisonError

_PROFILING_COMPARISON_SCHEMA = "smonitor.profiling-comparison@1"
_P95_TAIL_SAMPLE_COUNT = 20


class _TimingObservation(TypedDict):
    p95_ms: int | float | None
    sample_count: int | None
    count: int | None
    series_limited: NotRequired[bool]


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
    observation: _TimingObservation = {
        "p95_ms": _p95(timing),
        "sample_count": sampled,
        "count": recorded,
    }
    if _mapping(timing).get("series_limited") is True:
        observation["series_limited"] = True
    return observation


def _sample_evidence(before, after, delta):
    if delta is None:
        return "unpaired_p95"
    if before is None or after is None:
        return "sample_counts_unavailable"
    if min(before, after) < _P95_TAIL_SAMPLE_COUNT:
        return "limited_samples"
    return "sample_counts_reported"


def _compare_timing(
    name, current, previous, *, current_omitted=0, previous_omitted=0
) -> _TimingComparison | None:
    previous_observation = _timing_observation(previous)
    current_observation = _timing_observation(current)
    before, after = previous_observation["p95_ms"], current_observation["p95_ms"]
    limited = (
        previous_observation.get("series_limited")
        or current_observation.get("series_limited")
        or (before is None and previous_omitted)
        or (after is None and current_omitted)
    )
    if before is None and after is None and not limited:
        return None
    delta = after - before if before is not None and after is not None else None
    evidence = (
        "profiling_series_limited"
        if limited
        else _sample_evidence(
            previous_observation["sample_count"], current_observation["sample_count"], delta
        )
    )
    return {
        "name": name,
        "previous": previous_observation,
        "current": current_observation,
        "delta_ms": delta,
        "evidence": evidence,
    }


def _omitted_timing_records(report):
    return _count(report.get("profiling_omitted_records")) or 0


def _timing_comparisons(current_report, previous_report) -> list[_TimingComparison]:
    current = _mapping(current_report.get("timings"))
    previous = _mapping(previous_report.get("timings"))
    current_omitted = _omitted_timing_records(current_report)
    previous_omitted = _omitted_timing_records(previous_report)
    entries = []
    for name in current.keys() | previous.keys():
        if not name or name == "***":
            continue
        entry = _compare_timing(
            name,
            current.get(name),
            previous.get(name),
            current_omitted=current_omitted,
            previous_omitted=previous_omitted,
        )
        if entry is not None and (
            entry["current"]["p95_ms"] is not None or entry["previous"]["p95_ms"] is not None
        ):
            entries.append(entry)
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
    result = {
        "schema": _PROFILING_COMPARISON_SCHEMA,
        "status": "available" if entries else "no_timings",
        "entries": entries,
    }
    omitted = {
        "previous": _omitted_timing_records(previous),
        "current": _omitted_timing_records(current),
    }
    if any(omitted.values()):
        result["omitted_timing_records"] = omitted
    return result
