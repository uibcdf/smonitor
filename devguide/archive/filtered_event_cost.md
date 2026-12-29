---
summary: Reduce work for filtered diagnostics while preserving emit previews
issue: MolI/smonitor#55
status: resolved
opened: 2026-12-28
closed: 2026-12-28
verification: measured
area: [core, performance]
guard: tests/test_filtered_cost.py::test_filtered_opt_out_does_not_construct_an_event
normative: devguide/api.md
blocked_by: []
supersedes: []
---

# Reduce work for filtered diagnostics while preserving emit previews

**Reported** on 2026-12-28 during operational review of `0d1744d`.

## What

A local Python 3.14.10 probe on `0d1744d` spent 21.13 µs per below-threshold
emission, including a full preview. Building its fingerprint separately took
8.48 µs. These are illustrative costs on a shared host.

```python
from timeit import timeit
import smonitor
from smonitor.core.fingerprint import build_event_fingerprint

m = smonitor.configure(handlers=[], capture_logging=False, capture_warnings=False)
fields = dict(source="app.run", code="DEMO", extra={"resource": "sample",
              "options": {"indices": [1, 2, 3]}})
emit = lambda: m.emit("DEBUG", "demo", **fields)
fingerprint = lambda: build_event_fingerprint(exception_type=None, **fields)
emit()
for operation in (emit, fingerprint):
    print(timeit(operation, number=5000) * 200)
```

## How

Preserve the public preview by default. Offer an explicit opt-out for
callers that ignore it. Avoid building context and identity for filtered
exception observations while keeping dispatch receipts local to each call.

## Why

A nested exploratory failure can run many times without reaching the
configured threshold. The outer operation still needs its error event.

## What was refuted

Returning an empty dictionary for every filtered event would break
`test_filtered_manager_emit_still_returns_preview`. Skipping exception
formatting or template resolution can change the order of callbacks
that emit other diagnostics or reconfigure the manager.

## Resolution

Commit `de39df8` preserves previews by default and adds the explicit
`preview_filtered=False` option. The guard fails if a disabled or
below-threshold opt-out constructs context, fingerprint, human summary or
resolved text. Related exception tests require a filtered inner observation
to leave the outer signal eligible to report. Canonical fingerprints still
agree with the original sorted JSON encoding.

The [repeatable measurements](../implementation_plan.md#filtered-event-cost)
on the same Python version gave 16.15–16.29 µs with default previews,
1.08–1.22 µs with the opt-out and 10.42–10.62 µs for the filtered exception
case. These are local observations.
