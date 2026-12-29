---
summary: Compare failure guidance and retry evidence for two selected attempts in Sentinel
issue: MolI/smonitor#56
status: active
opened: 2026-12-28
closed:
verification: inspected
area: [sentinel, guidance]
guard:
normative:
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
