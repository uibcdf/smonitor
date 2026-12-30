---
summary: Reuse profiling percentiles in repeated reports
issue: MolI/smonitor#66
status: active
opened: 2026-12-29
closed:
verification: inspected
area: [profiling, reporting, sentinel]
guard:
normative:
blocked_by: []
supersedes: []
---

# Reuse profiling percentiles in repeated reports

## What

Reuse exact P50 and P95 values when an existing timing series has received
no new samples since the last report.

## How

Associate both values with the sample-series count. Refresh them from the
same bounded sample window after a write while holding the existing profiling
lock. Build fresh report rows on every read.

## Why

Every profiling report and rich bundle sorts up to 1,024 values from each
timing series. Successive Sentinel checkpoints can carry many unchanged
series. Repeating the sort increases CPU time and extends the period for
which sampling waits on the profiling lock.

## Acceptance

Measure reports and atomic summary bundles with unchanged and sparsely updated
series. Check a cold report, ingestion, sample-window rotation, exact
percentiles and isolation between returned reports.
