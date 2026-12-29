---
summary: Compare failure guidance and retry evidence for two selected attempts in Sentinel
issue: MolI/smonitor#56
status: resolved
opened: 2026-12-28
closed: 2026-12-28
verification: reproduced
area: [sentinel, guidance]
guard: tests/test_attempt_guidance.py::test_attempts_in_one_session_keep_actions_and_causes_separate
normative: devguide/api.md
blocked_by: []
supersedes: []
---

# Compare failure guidance and retry evidence for two selected attempts in Sentinel

**Reported** on 2026-12-28 during operational review of `0d1744d`.

## What

In a long-lived session the same rich capture can contain a failed attempt,
an unrelated operation and a corrected call. The existing single-attempt
guidance query can filter each attempt separately. Comparing retained counts
across whole runs can still include historical failures.

## How

Use a pair of distinct correlation selectors. Reuse local guidance rules,
apply the stricter omissions from either input and show only approved matches.
Group explicitly recorded cause codes with the matched rule, and keep
the caller's independent result check separate from observed diagnostics.

## Why

A person reading Sentinel or an agent reading JSON needs to know which
action applies to the retry. Neither can infer the native result from an
empty, filtered or incomplete diagnostic window.

## What was refuted

Existing fingerprint comparisons cannot distinguish attempts when a single
buffer contains both. Exported rows can overlap incident samples, so adding
their counts overstates the number of independent failures.

## Resolution

The mixed-attempt regression first failed on `de39df8` because the pair
query was missing. Commit `ee9e758` adds the Python query, JSON CLI and
optional offline report. The guard requires one read of a shared capture,
independent counts of rows and samples, one action per matched rule,
separate approved cause codes and exclusion of an unrelated attempt.
Other tests combine omissions across separate files and keep the native
result check independent of the available evidence.

The [retry control](../implementation_plan.md#molsysmt-retry-check)
checks a corrected contact map against a known reference. It records
the array comparison separately from the diagnostic comparison.
