"""Compare bounded selected-call aggregates without inferring a call graph from P95s."""

from __future__ import annotations

import json
from collections import Counter, defaultdict
from dataclasses import dataclass
from heapq import nsmallest
from pathlib import Path

from ._bundle_input import _unique_object
from ._call_observation import _MODE_CLOCKS, _TARGET_LABEL
from ._diagnostics import ObservationError
from ._profiling_policy import _valid_workload

_CLOCKS = {"wall": "wall_ns", "cpu": "thread_cpu_ns"}
_GAPS = (
    "callback_errors",
    "observation_errors",
    "dropped_entries",
    "unmatched_exits",
    "unattributed_entries",
    "open_frames_at_stop",
)


@dataclass
class _Capture:
    workload: str | None
    targets: dict[str, str]
    coverage: dict
    functions: dict[str, Counter]
    dependencies: dict[tuple[str, str], Counter]


def _number(value):
    if type(value) is not int or not 0 <= value < 2**63:
        raise ValueError
    return value


def _target_cost(row, clocks, *, dependency=False):
    calls = _number(row["calls"])
    unwinds = _number(row["unwinds"])
    if not calls or unwinds > calls:
        raise ValueError
    if not dependency and _number(row["returns"]) + unwinds != calls:
        raise ValueError
    cost = Counter(calls=calls, unwinds=unwinds)
    for metric, clock in _CLOCKS.items():
        inclusive = "inclusive_" + clock
        exclusive = "selected_exclusive_" + clock
        if metric not in clocks:
            if row[inclusive] is not None or (not dependency and row[exclusive] is not None):
                raise ValueError
            continue
        cost[inclusive] = _number(row[inclusive])
        if not dependency:
            cost[exclusive] = _number(row[exclusive])
            if cost[exclusive] > cost[inclusive]:
                raise ValueError
    return cost


def _functions(threads, targets, clocks):
    functions = defaultdict(Counter)
    for sequence, thread in enumerate(threads):
        if _number(thread["sequence"]) != sequence or not isinstance(thread["targets"], dict):
            raise ValueError
        for name, row in thread["targets"].items():
            if name not in targets:
                raise ValueError
            functions[name].update(_target_cost(row, clocks))
    return dict(functions)


def _dependencies(rows, functions, clocks):
    """Verify incoming calls and selected child clocks, including recursion."""
    if not isinstance(rows, list) or len(rows) > len(functions) * (len(functions) + 1):
        raise ValueError
    incoming, children = defaultdict(Counter), defaultdict(Counter)
    pairs = {}
    for row in rows:
        parent, target = row["parent"], row["target"]
        if target not in functions or (parent is not None and parent not in functions):
            raise ValueError
        key = parent, target
        if key in pairs:
            raise ValueError
        cost = pairs[key] = _target_cost(row, clocks, dependency=True)
        incoming[target].update(cost)
        if parent is not None:
            children[parent].update(cost)
    for name, totals in functions.items():
        if any(incoming[name][k] != totals[k] for k in ("calls", "unwinds")):
            raise ValueError
        for metric in clocks:
            clock = _CLOCKS[metric]
            inclusive = "inclusive_" + clock
            if incoming[name][inclusive] != totals[inclusive]:
                raise ValueError
            if (
                totals[inclusive] - children[name][inclusive]
                != totals["selected_exclusive_" + clock]
            ):
                raise ValueError
    return {pair: cost for pair, cost in pairs.items() if pair[0] is not None}


def _read_capture(source):
    report = source
    if isinstance(source, (str, Path)):
        report = json.loads(
            Path(source).read_text(encoding="utf-8"), object_pairs_hook=_unique_object
        )
    if not isinstance(report, dict):
        raise ValueError
    workload = report.get("workload_id")
    if (
        report["schema"] != "smonitor.call-observation@1"
        or report["backend"] != "cpython.sys.monitoring"
        or report["mode"] not in _MODE_CLOCKS
        or report["identity"] not in ("code", "callable")
        or report["thread_scope"] not in ("current", "all")
        or report["status"] not in ("observed", "incomplete")
        or type(report["tool_released"]) is not bool
        or (workload is not None and not _valid_workload(workload))
        or not isinstance(report["targets"], list)
        or not 1 <= len(report["targets"]) <= 64
        or not isinstance(report["threads"], list)
        or len(report["threads"]) > (1 if report["thread_scope"] == "current" else 1024)
    ):
        raise ValueError
    targets = {}
    for entry in report["targets"]:
        name, kind = entry["label"], entry["kind"]
        if not _TARGET_LABEL.fullmatch(name) or name in targets or kind not in ("python", "native"):
            raise ValueError
        targets[name] = kind

    gaps = {key: count for key in _GAPS if (count := _number(report[key]))}
    incomplete = report["status"] != "observed" or not report["tool_released"] or bool(gaps)
    coverage = {
        "mode": report["mode"],
        "identity": report["identity"],
        "thread_scope": report["thread_scope"],
        "threads": len(report["threads"]),
        "targets": len(targets),
        "dependencies_tracked": "dependencies" in report,
        "incomplete": incomplete,
        "gaps": gaps,
    }
    # Interrupted scopes can have open stacks. They cannot support a ranking.
    functions, dependencies = {}, {}
    if not incomplete:
        clocks = _MODE_CLOCKS[report["mode"]]
        functions = _functions(report["threads"], targets, clocks)
        if "dependencies" in report:
            dependencies = _dependencies(report["dependencies"], functions, clocks)
    return _Capture(workload, targets, coverage, functions, dependencies)


def _load(source):
    try:
        return _read_capture(source)
    except (ValueError, TypeError, KeyError, OSError, RecursionError):
        raise ObservationError("SMONITOR-BOTTLENECK-INPUT") from None


def _evidence_issue(current, previous, metric):
    if current.coverage["incomplete"] or (previous and previous.coverage["incomplete"]):
        return "incomplete_observation"
    if previous:
        if not current.workload or not previous.workload:
            return "workload_unavailable"
        if current.workload != previous.workload:
            return "workload_mismatch"
        fields = ("identity", "mode", "thread_scope", "dependencies_tracked")
        if current.targets != previous.targets or any(
            current.coverage[k] != previous.coverage[k] for k in fields
        ):
            return "selection_mismatch"
    if metric != "calls" and metric not in _MODE_CLOCKS[current.coverage["mode"]]:
        return "timings_unavailable"
    return None


def _change(current, previous, key):
    delta_calls = current["calls"] - previous["calls"]
    if key == "calls":
        return {"delta_calls": delta_calls}
    delta = current[key] - previous[key]
    volume = cost = None
    if previous["calls"] and current["calls"]:
        # Price the call-count change at the reference mean. Keep rounding
        # local to this term so both effects always add back to the delta.
        volume = round(delta_calls * previous[key] / previous["calls"])
        cost = delta - volume
    return {
        "delta_calls": delta_calls,
        "delta_ns": delta,
        "volume_effect_ns": volume,
        "cost_effect_ns": cost,
    }


def _rank(current, previous, metric, limit, *, targets=None):
    function_rows = targets is not None
    prefix = "selected_exclusive_" if function_rows else "inclusive_"
    key = "calls" if metric == "calls" else prefix + _CLOCKS[metric]
    empty = Counter()
    keys = current.keys() if previous is None else current.keys() | previous.keys()

    def order(name):
        value = current.get(name, empty)[key]
        before = 0 if previous is None else previous.get(name, empty)[key]
        return (before - value, -value, name)

    rows = []
    for name in nsmallest(limit, keys, key=order):
        totals = current.get(name, empty)
        row = {"calls": totals["calls"], "unwinds": totals["unwinds"]}
        row["inclusive_ns"] = None if key == "calls" else totals["inclusive_" + _CLOCKS[metric]]
        if function_rows:
            row.update(
                target=name,
                kind=targets[name],
                selected_exclusive_ns=None if key == "calls" else totals[key],
            )
        else:
            row.update(parent=name[0], target=name[1])
        if previous is not None:
            row["change"] = _change(totals, previous.get(name, empty), key)
        rows.append(row)
    return rows, len(keys) - len(rows)


def _analyze(observation, *, previous, metric, limit):
    if (
        metric not in (None, "wall", "cpu", "calls")
        or type(limit) is not int
        or not 1 <= limit <= 64
    ):
        raise ObservationError("SMONITOR-BOTTLENECK-OPTIONS")
    current = _load(observation)
    baseline = _load(previous) if previous is not None else None
    if metric is None:
        clocks = _MODE_CLOCKS[current.coverage["mode"]]
        metric = clocks[0] if clocks else "calls"
    result = {
        "schema": "smonitor.bottlenecks@1",
        "metric": metric,
        "coverage": {"current": current.coverage},
        "functions": [],
        "dependencies": [],
    }
    if baseline:
        result["coverage"]["previous"] = baseline.coverage
    if reason := _evidence_issue(current, baseline, metric):
        return {**result, "status": "insufficient_evidence", "reason": reason}
    result["functions"], result["omitted_functions"] = _rank(
        current.functions,
        baseline.functions if baseline else None,
        metric,
        limit,
        targets=current.targets,
    )
    result["dependencies"], result["omitted_dependencies"] = _rank(
        current.dependencies, baseline.dependencies if baseline else None, metric, limit
    )
    result["status"] = "available" if result["functions"] else "no_calls"
    return result
