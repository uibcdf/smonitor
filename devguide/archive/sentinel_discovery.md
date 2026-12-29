---
summary: Discover costly synchronous calls inside approved packages for Sentinel
issue: MolI/smonitor#60
status: resolved
opened: 2026-12-29
closed: 2026-12-29
verification: reproduced
area: [sentinel, profiling]
guard: tests/test_call_discovery.py::test_discovery_selects_late_hot_code_and_hands_off_without_wrapping
normative: docs/content/developer/observation.md
blocked_by: []
supersedes: []
---

# Discover costly synchronous calls inside approved packages for Sentinel

**Reported** during the review of private main `db16716`.

## What

[MolI/smonitor#57](https://git.uibcdf.org/MolI/smonitor/issues/57)
allows exact selected-call comparisons. The pilot had to name four
functions before it could measure the operation. This requires knowledge
of the implementation of the observed libraries.

## How

Discover entered synchronous Python functions from a bounded selection
of packages on the calling thread. Collect counts and clocks with the
existing monitoring backend. Supply a small ranked selection to a
second, explicit observation in the same interpreter.

## Why

Seeing measured candidates helps users find the code worth investigating.
The caller owns the decision to repeat an operation and the check of its
scientific output. Exploratory timings include extra monitoring overhead.

## What was refuted

Looking only at a function's public module label can attribute a decorator
wrapper to the module of the wrapped function. Scanning an import tree
misses code loaded later and can have import side effects. Recording
only the first few functions can miss expensive work late in the run.

## Resolution

The guard failed at `db16716` because the profiling API lacked discovery.
Commit `ab4f32d` collects bounded per-code aggregates from executed Python
bodies and ranks them once the scope closes. The test enters two other
bodies before the most frequent function. With a limit of two, the actual
hot code object must still rank first and work in a focused observation.
This catches truncation at entry and accidental dependence on wrappers.
Budget exhaustion and restricted capture yield an empty selection.

Commit `ff05793` runs the published example as a test and extends the
[MolSysMT pilot](../implementation_plan.md#automatic-call-discovery) to
measure the cost of scanning a workload with other libraries. The user
controls repetition, target reuse and the separate output comparison.
