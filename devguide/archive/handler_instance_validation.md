---
summary: Validate handler instances before replacing working outputs.
issue: MolI/smonitor#48
status: resolved
opened: 2026-12-28
closed: 2026-12-28
severity: high
verification: reproduced
area: [configuration, handlers]
guard: tests/test_config_surface_agreement.py::test_invalid_handler_entries_cannot_replace_a_working_handler
normative:
blocked_by: []
supersedes: []
---

# Validate handler instances before replacing working outputs

The routing guide supplied handler names as configuration entries. Strict
validation accepted them. An error reached the buffer, yet the route selected
neither console nor JSON and reported no handler error.

Reproduced against 0.23.0 and dd33233 on Python 3.14.

## Resolution in `dd46d28`

File validation identifies the bad index without echoing its value. A permissive
import skips a malformed list and invalid runtime entries fail before replacing
working handlers. The guard checks both paths. A separate test executes the guide
example and inspects console and JSON output.
