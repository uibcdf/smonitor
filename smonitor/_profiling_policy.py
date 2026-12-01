"""Evaluate explicit P95 bounds for two saved captures of one workload."""

from __future__ import annotations

import json
import re
from pathlib import Path

from ._bundle_input import _count, _mapping, _unique_object
from ._diagnostics import ProfilingPolicyError
from ._profiling_comparison import (
    _compare_timing,
    _hide_profiling_names,
    _load_profiling_inputs,
    _nonnegative_duration,
    _omitted_timing_records,
    _timing_observation,
)

_POLICY_SCHEMA = "smonitor.profiling-policy@1"
_RESULT_SCHEMA = "smonitor.profiling-policy-result@1"
_WORKLOAD_ID = re.compile(r"[A-Za-z0-9][A-Za-z0-9_.-]{0,127}")
_POLICY_EXIT_CODES = {
    "within_tolerance": 0,
    "outside_tolerance": 1,
    "insufficient_evidence": 3,
}


def _valid_workload(value):
    return isinstance(value, str) and _WORKLOAD_ID.fullmatch(value) is not None


def _load_policy(path):
    if path is None:
        return None
    try:
        policy = json.loads(
            Path(path).read_text(encoding="utf-8"), object_pairs_hook=_unique_object
        )
    except (OSError, ValueError, RecursionError) as error:
        raise ProfilingPolicyError() from error
    if (
        not isinstance(policy, dict)
        or policy.keys() != {"schema", "workload_id", "checks"}
        or policy["schema"] != _POLICY_SCHEMA
        or not _valid_workload(policy["workload_id"])
        or not isinstance(policy["checks"], list)
        or not policy["checks"]
    ):
        raise ProfilingPolicyError()

    names = set()
    for check in policy["checks"]:
        if not isinstance(check, dict) or check.keys() != {
            "name",
            "max_p95_increase_ms",
            "min_samples",
        }:
            raise ProfilingPolicyError()
        name = check["name"]
        if (
            not isinstance(name, str)
            or not name.strip()
            or name == "***"
            or name in names
            or _nonnegative_duration(check["max_p95_increase_ms"]) is None
            or not _count(check["min_samples"])
        ):
            raise ProfilingPolicyError()
        names.add(name)
    return policy


def _workload_issue(current, previous, redactions, expected):
    if _hide_profiling_names(redactions):
        return "profiling_redacted"
    if {"profiling_meta", "profiling_meta.workload_id"}.intersection(redactions.fields):
        return "workload_redacted"
    observed = [_workload_id(report) for report in (current, previous)]
    if None in observed:
        return "workload_unavailable"
    if any(workload != expected for workload in observed):
        return "workload_mismatch"
    return None


def _workload_id(report):
    value = _mapping(report.get("profiling_meta")).get("workload_id")
    return value if _valid_workload(value) else None


def _policy_report(report, policy):
    timings = _mapping(report.get("timings"))
    return {
        "profiling_meta": {"workload_id": _workload_id(report)},
        "profiling_omitted_records": _omitted_timing_records(report),
        "timings": {
            name: _timing_observation(timings.get(name))
            for check in policy["checks"]
            if (name := check["name"]) in timings
        },
    }


def _check_timing(check, entry):
    before = entry["previous"]["sample_count"] if entry else None
    after = entry["current"]["sample_count"] if entry else None
    delta = entry["delta_ms"] if entry else None
    reason = None
    if entry and entry["evidence"] == "profiling_series_limited":
        reason = "profiling_series_limited"
    elif delta is None:
        reason = "unpaired_p95"
    elif before is None or after is None:
        reason = "sample_counts_unavailable"
    elif min(before, after) < check["min_samples"]:
        reason = "insufficient_samples"

    status = "within_tolerance"
    if reason is not None:
        status = "insufficient_evidence"
    elif delta > check["max_p95_increase_ms"]:
        status = "outside_tolerance"
    return {
        **check,
        "status": status,
        "reason": reason,
        "delta_ms": delta,
        "previous_samples": before,
        "current_samples": after,
    }


def _evaluate_policy(current, previous, redactions, policy):
    reason = _workload_issue(current, previous, redactions, policy["workload_id"])
    if reason is not None:
        return {
            "schema": _RESULT_SCHEMA,
            "status": "insufficient_evidence",
            "reason": reason,
            "checks": [],
        }

    after = _mapping(current.get("timings"))
    before = _mapping(previous.get("timings"))
    current_omitted = _omitted_timing_records(current)
    previous_omitted = _omitted_timing_records(previous)
    checks = []
    for check in policy["checks"]:
        name = check["name"]
        entry = _compare_timing(
            name,
            after.get(name),
            before.get(name),
            current_omitted=current_omitted,
            previous_omitted=previous_omitted,
        )
        checks.append(_check_timing(check, entry))
    statuses = {check["status"] for check in checks}
    if "outside_tolerance" in statuses:
        status = "outside_tolerance"
    elif "insufficient_evidence" in statuses:
        status = "insufficient_evidence"
        reason = "checks_incomplete"
    else:
        status = "within_tolerance"
    return {"schema": _RESULT_SCHEMA, "status": status, "reason": reason, "checks": checks}


def _evaluate_profiling_policy(current_path, previous_path, policy_path):
    policy = _load_policy(policy_path)
    current, previous, redactions = _load_profiling_inputs(current_path, previous_path)
    return _evaluate_policy(current, previous, redactions, policy)
