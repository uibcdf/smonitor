---
summary: Reduce automatic discovery overhead while preserving call attribution
issue: MolI/smonitor#61
status: resolved
opened: 2026-12-29
closed: 2026-12-29
verification: measured
area: [sentinel, profiling]
guard: tests/test_call_discovery.py::test_discovery_reads_only_the_requested_clock
normative: docs/content/developer/observation.md
blocked_by: []
supersedes: []
---

# Reduce automatic discovery overhead while preserving call attribution

**Reported** after the [MolI/smonitor#60](https://git.uibcdf.org/MolI/smonitor/issues/60)
contact control at `8d7bbd7`.

## What

The [contact pilot](../implementation_plan.md#automatic-call-discovery)
used 12.58 ms of process CPU per analysis without monitoring, 27.72 ms
during discovery and 16.54 ms with 26 fixed targets. The single pass
covered three analyses per mode. It found 597 eligible entries. The
number of Python entries outside those namespaces was unknown.

## How

Measure the costs of matched functions and unrelated calls independently.
Remove unused clock reads and avoid repeated work during callbacks.
Verify that discovery still returns the same code objects, counts,
unwinds and nested times, or withholds the selection on incomplete runs.
Repeat the same scientific control with both revisions.

## Why

Discovery overhead can distort the attribution that drives the next
measurement. The focused observer still needs both clocks for its public
report. Discovery only exposes a single metric.

## What was refuted

Disabling all future entry events for an initially unrelated code object
can miss the same code running later in an approved namespace. A decorated
function can carry a different module name from its executing globals.
Sampling entries would change call counts and the meaning of the budgets.

## Resolution

At `8d7bbd7` the guard observed four reads of each clock for two nested
calls in either timing mode. Commit `d5a2022` reads only the requested
clock. The guard checks the exact number of reads and both nested times.
The count-only case requires zero clock reads during the calls. Selected
children subtract their elapsed time from the immediate selected parent,
including in recursion. The existing focused observer keeps both clocks.

The callback checks the executing module on every entry. A bounded
dictionary local to that callback avoids repeated package prefix tests.
New modules remain eligible even when the dictionary fills. Each selected
call still checks the current capture policy. Tests exercise code used
under different globals and a restriction introduced after selection.

As measured with
`PYTHONPATH="$checkout" python -B "$script"` using
[`benchmarks/discovery_cost.py`](../../benchmarks/discovery_cost.py)
from `d5a2022`, the wall-mode pair fell from 20,377–21,156 to 6,239–6,252
ns of process CPU. Adding 48 unrelated calls reduced the relative gain.
See the [full procedure](../implementation_plan.md#discovery-cost) for
both revisions, the mixed case and the application control.
