"""Standalone Sentinel view of a selected-call analysis."""

from html import escape

from ._html_report import _page, _table, _write_document

_METRICS = {"wall": "Wall time", "cpu": "Thread CPU time", "calls": "Call count"}
_DISCOVERY_GAPS = {
    "event_limit": "The call limit was reached. Shorten the workload or increase max_events.",
    "candidate_limit": "Too many functions were encountered. Narrow the packages or increase max_candidates.",
    "depth_limit": "Selected calls exceeded max_depth. Inspect recursion or choose a narrower scope.",
    "ambiguous_code": "A code object ran under multiple namespaces. Select explicit targets instead.",
    "capture_restricted": "The active diagnostic scope restricts automatic discovery.",
    "observation_error": "Check the monitoring tool, callback clocks and scope cleanup.",
}
_REASONS = {
    "incomplete_observation": "Repeat the incomplete scope. Check observation limits, callback errors and open frames at exit.",
    "workload_unavailable": "Record both scopes with the same explicit workload ID.",
    "workload_mismatch": "Select two observations of the same workload.",
    "selection_mismatch": "Match target labels and kinds, identity, thread scope, mode and dependency tracking.",
    "timings_unavailable": (
        "This clock was disabled. Omit --metric to use the recorded metric, "
        "choose --metric calls or repeat the observation with both clocks enabled."
    ),
}
_STYLE = """
  .finding { padding: 1rem 1.25rem; border-left: .3rem solid #236f76;
             background: #e3f3f1; border-radius: .3rem; overflow-wrap: anywhere; }
  .finding p { margin: .35rem 0 0; }
  td { font-variant-numeric: tabular-nums; }
  td:first-child { font-family: ui-monospace, monospace; }
  td:not(:first-child) { white-space: nowrap; }
"""


def _duration(ns, *, signed=False):
    if ns is None:
        return None
    sign = "+" if signed and ns > 0 else ""
    for divisor, unit in ((1_000_000_000, "s"), (1_000_000, "ms"), (1_000, "µs")):
        if abs(ns) >= divisor:
            return f"{sign}{ns / divisor:.3f} {unit}"
    return f"{sign}{ns:g} ns"


def _finding(row, dependency, timed):
    name = escape(row["target"])
    if dependency:
        name = f"{escape(row['parent'])} → {name}"
    change = row.get("change")
    if change is None:
        advice = "Compare the same workload with a reference to measure changes."
    elif change.get("delta_ns", change["delta_calls"]) <= 0:
        return '<p class="finding">No increase in this ranking.</p>'
    elif row["calls"] == change["delta_calls"]:
        advice = "This work first appeared in the current capture. Check what enabled it."
    elif not timed:
        advice = "Check repeated work and measure the duration before optimizing."
    elif change["volume_effect_ns"] == change["cost_effect_ns"]:
        advice = "Call volume and cost per call contributed equally to the measured increase."
    elif change["volume_effect_ns"] > change["cost_effect_ns"]:
        advice = "Call volume contributed most to the increase. Check for repeated work on the same input."
    else:
        advice = "Cost per call contributed most to the increase. Compare inputs and inspect nested work."
    return f'<div class="finding"><strong>{name}</strong><p>{advice}</p></div>'


def _ranking(result, *, dependency):
    key = "dependencies" if dependency else "functions"
    entries = result[key]
    timed = result["metric"] != "calls"
    comparing = "previous" in result["coverage"]
    if dependency:
        headings = ["Selected parent → target", "Calls", "Unwinds"]
        clock = "inclusive_ns"
        note = "Times include descendants and may overlap. Unselected functions may lie between these labels."
        empty = "No nested selected calls were observed."
        if not result["coverage"]["current"]["dependencies_tracked"]:
            empty = "Enable track_dependencies=True to record selected parents."
    else:
        headings = ["Target", "Calls", "Unwinds"]
        clock = "selected_exclusive_ns"
        note = "Self time excludes selected children on the same thread. Unselected work remains included."
        empty = "No selected calls were observed."
    if timed:
        headings += ["Inclusive time" if dependency else "Self time", "Mean per call"]
    if comparing:
        headings.append("Δ calls")
        if timed:
            headings += ["Δ time", "Call volume effect", "Cost per call effect"]
    rows = []
    for entry in entries:
        name = entry["target"]
        if dependency:
            name = f"{entry['parent']} → {name}"
        row = [name, entry["calls"], entry["unwinds"]]
        if timed:
            mean = entry[clock] / entry["calls"] if entry["calls"] else None
            row.extend((_duration(entry[clock]), _duration(mean)))
        if comparing:
            change = entry["change"]
            row.append(f"{change['delta_calls']:+d}")
            if timed:
                row.extend(
                    _duration(change[field], signed=True)
                    for field in ("delta_ns", "volume_effect_ns", "cost_effect_ns")
                )
        rows.append(row)
    content = [f'<section><h2 id="{key}">Selected {key}</h2>']
    if entries:
        content.append(_finding(entries[0], dependency, timed))
        if timed:
            content.append(f"<p>{note}</p>")
        elif dependency:
            content.append("<p>Unselected functions may lie between these labels.</p>")
    content.append(_table(headings, rows, section=key, empty=empty))
    if omitted := result["omitted_" + key]:
        label = "row" if omitted == 1 else "rows"
        content.append(f"<p>{omitted} more {label} outside the display limit.</p>")
    content.append("</section>")
    return "".join(content)


def render_bottlenecks(result, output_path):
    """Render only the selected fields of a bottleneck result."""
    current = result["coverage"]["current"]
    comparing = "previous" in result["coverage"]
    metric = _METRICS[result["metric"]]
    subtitle = (
        f"{metric} · Selected targets {current['targets']} · Observed threads {current['threads']}"
    )
    if result["status"] == "insufficient_evidence":
        advice = _REASONS[result["reason"]]
        content = f"<section><h2>Insufficient evidence</h2><p>{advice}</p></section>"
    elif result["status"] == "no_calls":
        content = "<section><h2>No selected calls</h2><p>Check the target identities and thread scope.</p></section>"
    else:
        subtitle += " · Largest increases first" if comparing else " · Largest totals first"
        content = _ranking(result, dependency=False) + _ranking(result, dependency=True)
        if result["metric"] != "calls":
            content += "<section><h2>Reading the clocks</h2>"
            if comparing:
                content += (
                    "<p>Δ time is the change in total time. Call volume prices extra or missing calls "
                    "at the previous mean. Cost per call shows the total effect of a changed mean "
                    "at the current count. Both effects need calls in both observations.</p>"
                )
            content += (
                "<p>Clocks include observation overhead. Concurrent thread durations can overlap. "
                "Repeat with the same inputs and verify the result after any change.</p></section>"
            )
    document = _page("Sentinel · Bottlenecks", subtitle, content, style=_STYLE)
    return _write_document(output_path, document)


def render_discovery(result, output_path):
    """Render only the measured shortlist and scope coverage."""
    coverage = result["coverage"]
    subtitle = (
        f"{_METRICS[result['metric']]} · Candidates {coverage['candidates']} · "
        f"Recorded calls {coverage['recorded_calls']} · Skipped entries {coverage['skipped_entries']}"
    )
    if result["status"] == "insufficient_evidence":
        advice = _DISCOVERY_GAPS[result["reason"]]
        content = f"<section><h2>Insufficient evidence</h2><p>{advice}</p></section>"
    elif result["status"] == "no_calls":
        content = (
            "<section><h2>No matching calls</h2><p>Check the package names and run the "
            "synchronous Python operation on the thread that entered the scope.</p></section>"
        )
    else:
        content = _ranking(result, dependency=False)
        mode = "counts" if result["metric"] == "calls" else result["metric"]
        content += (
            "<section><h2>Measure the shortlist</h2><p>Discovery adds monitoring overhead. "
            f'Use <code>observe_calls(scan.targets(), mode="{mode}", track_dependencies=True)</code> '
            "in the same process to keep this metric. Omit the mode for both clocks. "
            "Compare the actual output "
            "before interpreting any speedup.</p></section>"
        )
    document = _page("Sentinel · Call discovery", subtitle, content, style=_STYLE)
    return _write_document(output_path, document)
