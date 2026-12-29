---
summary: Choose a single timing clock for focused observation in Sentinel
issue: MolI/smonitor#64
status: active
opened: 2026-12-29
closed:
verification: inspected
area: [sentinel, profiling]
guard:
normative:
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
