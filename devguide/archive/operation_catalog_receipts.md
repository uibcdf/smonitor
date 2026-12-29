---
summary: Observe selected catalog diagnostics across handler changes.
issue: MolI/smonitor#46
status: resolved
opened: 2026-12-28
closed: 2026-12-28
verification: reproduced
area: [observation, integrations]
guard: tests/test_observe_diagnostics.py::test_selected_delivery_after_filters_survives_handler_replacement
normative:
blocked_by: []
supersedes: []
---

# Observe selected catalog diagnostics across handler changes

Recorda used a temporary handler and operation IDs to select diagnostics.
Replacing the handler list or changing a route could make a detached observer
indistinguishable from an operation with no diagnostics.

The receiving implementation is tracked in [Recorda #27](https://git.uibcdf.org/MolI/recorda/issues/27).

## Resolution in `dc266fc`

The application can now use `observe_diagnostics` with approved provider roots.
The receipt survives handler replacement and exposes overflow and disabled
monitoring. The guard filters an error, changes destinations and observes the
final routed identity even with no destination. Separate cases cover interleaved
tasks, exceptions, deferred summaries and native warning delivery.
