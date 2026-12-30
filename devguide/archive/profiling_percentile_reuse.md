---
summary: Reuse profiling percentiles in repeated reports
issue: MolI/smonitor#66
status: resolved
opened: 2026-12-29
closed: 2026-12-29
verification: measured
area: [profiling, reporting, sentinel]
guard: tests/test_profiling_extended.py::test_reports_sort_only_updated_sample_windows
normative: docs/content/developer/profiling.md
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

## Resolution

`b02d362` associates P50 and P95 with the series count. The count increases
even as a full timing window overwrites an old sample. The guard observes
two sorts on the first report and zero on the second. An append to the full
window then triggers one sort during bundle collection and moves both
percentiles. Editing an earlier report leaves the cached values intact.

The [profiling report measurements](../implementation_plan.md#profiling-report-cost)
show lower CPU cost for repeated reports and atomic summary bundles. When
all 128 series received new durations before every report, the candidate
ran slightly slower in the local microbenchmark. That case still requires
sorting the entire set of updated windows. The cache holds two exact
percentiles and a count per previously reported series.
