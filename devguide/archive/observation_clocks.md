---
summary: Choose a single timing clock for focused observation in Sentinel
issue: MolI/smonitor#64
status: resolved
opened: 2026-12-29
closed: 2026-12-29
verification: reproduced
area: [sentinel, profiling]
guard: tests/test_call_dependencies.py::test_single_clock_observations_read_only_the_selected_clock
normative: docs/content/developer/observation.md
blocked_by: []
supersedes: []
---

# Choose a single timing clock for focused observation in Sentinel

**Reported** after [MolI/smonitor#62](https://git.uibcdf.org/MolI/smonitor/issues/62)
at `2e21cde`.

## What

Let a caller request just elapsed time or just thread CPU time from
`smonitor.profiling.observe_calls`. Preserve both the two-clock default and
the existing counts mode. Keep the same aggregate fields on functions and
selected dependencies.

## How

Select the clocks at scope creation. Read only those clocks on entry and
exit, and carry the choice through child subtraction and dependency totals.
Have Sentinel validate each recorded clock and default to an available
metric. Exercise the same fixed selection on the MolSysMT contact control.

## Why

A developer tracing latency currently pays for thread CPU samples on every
selected call. A CPU investigation likewise collects elapsed time even
when the question only concerns running time on the selected thread.

## What was refuted

Choosing a metric after capture only changes the ranking. It cannot avoid
clock reads. A missing duration must remain distinguishable from a real
measurement of zero nanoseconds.

## Resolution

At `2e21cde` both new modes failed at construction with
`SMONITOR-OBSERVATION-INVALID`. Commit `fb87b83` enables each clock
independently. The guard makes any per-call read of the disabled clock
fail. It supplies six exact ticks to the other clock and checks parent
subtraction, a zero-duration root, null fields and both scope totals.
Sentinel rejects inconsistent rows, preserves call ranking in every mode
and returns `timings_unavailable` for an absent clock. Commit `b36fe49`
suggests a matching focused mode on the discovery page.

Commit `9af50aa` extends both benchmarks for the
[measurement procedure](../implementation_plan.md#compare-observation-modes).
The nested pair with dependency tracking took 8.41–8.45 µs of process
CPU using elapsed time alone and 13.71–14.33 µs with both clocks. Track
the separate MolSysMT control in [MolI/smonitor#51](https://git.uibcdf.org/MolI/smonitor/issues/51).
