---
summary: Rank selected functions and dependencies by measured cost in Sentinel
issue: MolI/smonitor#57
status: active
opened: 2026-12-28
closed:
verification: inspected
area: [sentinel, profiling]
guard:
normative:
blocked_by: []
supersedes: []
---

# Rank selected functions and dependencies by measured cost in Sentinel

**Reported** during the review of private main `2688d69` on 2026-12-28.

## What

Two parents can call the same function. The selected-call observation
retains per-thread totals and subtracts selected children when calculating
exclusive time. It discards the relationship between the selected parent
and child at return. After a slowdown, a reader cannot tell which parent
increased the work.

## How

Reuse the existing per-thread stack. Opt into a bounded aggregate for
each pair of selected labels. Compare observations of the same workload
and target selection in Sentinel. Separate how often work ran from how
long it took per call. Expose the same evidence to an agent and a person.

## Why

A caller can remove repeated work even when the implementation of its
dependency is unchanged. The resulting scientific output needs a separate
check. A partial observation cannot support definitive rankings.

## What was refuted

Multiplying a P95 by the number of calls cannot yield a measured total.
Summing inclusive times counts nested work more than once. A selected
ancestor can be separated from its selected child by unobserved functions.
The relationship alone cannot establish the direct caller or a root cause.
