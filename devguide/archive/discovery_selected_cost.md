---
summary: Reduce automatic discovery cost for selected calls
issue: MolI/smonitor#65
status: resolved
opened: 2026-12-29
closed: 2026-12-29
verification: measured
area: [sentinel, profiling]
guard: tests/test_call_discovery.py::test_recursive_cost_subtracts_each_child_once
normative: docs/content/developer/observation.md
blocked_by: []
supersedes: []
---

# Reduce automatic discovery cost for selected calls

**Reported** after the contact control at `6f402c2` in
[MolI/smonitor#51](https://git.uibcdf.org/MolI/smonitor/issues/51).

## What

Reduce discovery cost per selected call. Check the cost on CPython with
a small workload and the MolSysMT contact control.

## How

Register a code object at its first eligible entry. Record later entries
directly in the callback. Choose the clock once at scope creation. Check
the module name in the current globals and the active capture policy on
each eligible entry.

## Why

Discovery receives Python starts throughout the interpreter. Each entry
currently obtains a Python frame object before examining its module name.
In the previous contact control one discovery process took 22.48 ms of
CPU per analysis, compared with 11.78 ms without observation.

## What was refuted

[The preceding discovery optimization](discovery_cost.md) ruled out
disabling starts based on the first namespace seen for an unselected code
object. That can hide later calls to the same code from approved packages.
CPython 3.12.8 and 3.14.10 return the function's stored module from
`sys._getframemodulename`. After rebinding `__name__` in the globals dictionary,
the accessor returned the old name. After assigning `function.__module__`
it returned that assignment. Either case can misattribute calls.

## Resolution

In `d14dd60`, first sightings register candidates separately and the
start callback records subsequent selected calls. The scope binds its
selected per-call clock once. The guard supplies exact clock samples to
recursive code and an exception so that omitted, duplicated or misattributed
samples fail. A separate test changes both the function's module attribute
and the globals dictionary, then checks ambiguity and the count recorded
before interruption.

The [paired measurements](../implementation_plan.md#discovery-entry-cost)
show lower CPU costs for two selected calls with each metric. Costs for
controls dominated by other packages overlapped. The MolSysMT comparison
is recorded in [MolI/smonitor#51](https://git.uibcdf.org/MolI/smonitor/issues/51).
