---
summary: Callable observation can invoke an unrelated object's __class__ property
issue: MolI/smonitor#63
status: active
opened: 2026-12-29
closed:
severity: medium
verification: reproduced
area: [profiling, observation]
guard:
normative:
blocked_by: []
supersedes: []
---

# Callable observation can invoke an unrelated object's `__class__` property

**Reported** at `46bd386` while investigating the cost of
[MolI/smonitor#62](https://git.uibcdf.org/MolI/smonitor/issues/62).

## What

The interpreter delivers CALL events for unrelated objects during callable
selection. Testing whether one is a method with `isinstance` can execute
a custom `__class__` property inside the callback.

## How

Enter `observe_calls({"work": selected}, identity="callable")`. Invoke a
callable instance whose `__class__` property records an access and raises
`RuntimeError`. Then invoke `selected`. Both application calls complete.
The property runs once and the report shows one callback error and
`status="incomplete"`. The later selected call is missing.

## Why

A type check can change application state and hide the very call a user
needs to measure. Suppressing the exception after the access leaves
that side effect in place.

## What was refuted

Default code identity did not read the property. Its report was complete.
The evidence concerns a global CALL callback. It does not establish an
issue with the body of either function.
