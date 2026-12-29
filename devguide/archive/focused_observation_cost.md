---
summary: Reduce the cost of focused Python call observation in Sentinel
issue: MolI/smonitor#62
status: resolved
opened: 2026-12-29
closed: 2026-12-29
verification: measured
area: [sentinel, profiling]
guard: tests/test_call_dependencies.py::test_focused_stack_allocations_follow_peak_depth
normative: docs/content/developer/observation.md
blocked_by: []
supersedes: []
---

# Reduce the cost of focused Python call observation in Sentinel

**Reported** after [MolI/smonitor#61](https://git.uibcdf.org/MolI/smonitor/issues/61)
at `46bd386`.

## What

The [automatic contact control](../implementation_plan.md#automatic-call-discovery)
took 15.69 ms of process CPU per analysis with 26 fixed functions and
dependency tracking. The same workload took 11.51 ms unobserved. The
redundant scope in `redundant.json` recorded 2,388 selected calls and
6,024 callbacks. The interpreter delivers exception unwinds globally.

## How

Measure selected calls, unrelated unwinds and short scopes independently.
Check the two timing clocks, nearest selected parents, recursion, failures,
thread boundaries and reporting limits. Repeat both the explicit and
automatically selected contact controls with the same input and revisions.

## Why

Users investigate a shortlist repeatedly after discovery. Observer work
on small functions can distort the timings that guide these investigations.

## What was refuted

Counting entries alone would lose time attribution. Removing the unwind
callback would leave exceptions on the stack. Dropping unrelated callbacks
from the report would silently change the meaning of an existing counter.

## Resolution

The guard counted 101 allocations of internal frame records for 101
selected calls at a maximum depth of two. Commit `88f71cf` reuses at
most two slots for that workload. The assertion checks both the allocation
bound and the root and nested relationships after reuse. A second test
replays exact wall and thread CPU clocks through an unwind and a later
root call. A global unwind outside the selection still counts as a
callback without touching the stack.

Commit `9a99c97` indexes functions and receivers using their identities
while the scope holds the selected objects. Commit `2d103ce` also fixes
[MolI/smonitor#63](https://git.uibcdf.org/MolI/smonitor/issues/63).
With `PYTHONPATH="$checkout" python -B "$script"` and
[`benchmarks/selected_call_cost.py`](../../benchmarks/selected_call_cost.py)
from `2d103ce`, the tracked pair took 13.89–13.95 µs of CPU against
19.38–19.54 µs at `46bd386`. See the
[measurement procedure](../implementation_plan.md#focused-observation-cost).
