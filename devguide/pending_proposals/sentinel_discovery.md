---
summary: Discover costly synchronous calls inside approved packages for Sentinel
issue: MolI/smonitor#60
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
