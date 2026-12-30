---
summary: Reduce automatic discovery namespace lookup cost
issue: MolI/smonitor#65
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

# Reduce automatic discovery namespace lookup cost

**Reported** after the contact control at `6f402c2` in
[MolI/smonitor#51](https://git.uibcdf.org/MolI/smonitor/issues/51).

## What

Reduce discovery cost by reading the executing module name directly in the
entry callback. Check the cost on CPython and with the MolSysMT contact
control.

## How

Use the executing frame's module-name accessor when the interpreter supplies
it. Keep the module-name cache bounded and verify scope membership on each
Python entry. Exercise changes to a live globals dictionary during discovery.

## Why

Discovery receives Python starts throughout the interpreter. Each entry
currently obtains a Python frame object before examining its module name.
In the previous contact control one discovery process took 22.48 ms of
CPU per analysis, compared with 11.78 ms without observation.

## What was refuted

[The preceding discovery optimization](discovery_cost.md) ruled out
disabling starts based on the first namespace seen for an unselected code
object. That can hide later calls to the same code from approved packages.

## Resolution
