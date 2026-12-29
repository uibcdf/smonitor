---
summary: Reduce the cost of focused Python call observation in Sentinel
issue: MolI/smonitor#62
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
