---
summary: Reduce automatic discovery overhead while preserving call attribution
issue: MolI/smonitor#61
status: active
opened: 2026-12-29
closed:
verification: measured
area: [sentinel, profiling]
guard:
normative:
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
