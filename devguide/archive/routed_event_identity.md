---
summary: Keep routed fingerprints and summaries consistent with delivered events.
issue: MolI/smonitor#50
status: resolved
opened: 2026-12-28
closed: 2026-12-28
severity: medium
verification: reproduced
area: [routing, reporting]
guard: tests/test_routed_identity.py::test_routed_identity_matches_direct_delivery_in_json_and_bundle
normative:
blocked_by: []
supersedes: []
---

# Keep routed fingerprints and summaries consistent with delivered events

A route changing DEMO-A to DEMO-B left the fingerprint and human summary attached
to DEMO-A. The report grouped different visible codes together, and a dropped
source could survive in the summary.

Reproduced against 0.23.0 and dd33233 on Python 3.14.

## Resolution in `6e9a778`

The policy engine refreshes derived fields after the last matching transformation.
The guard compares a routed event with direct emissions in JSON, the event buffer
and a support bundle. Explicitly dropped fields stay absent. Admission and
duplicate suppression retain their original inputs.
