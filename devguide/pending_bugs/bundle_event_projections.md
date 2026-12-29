---
summary: Honor event-field redactions in bundle counts, rankings and recurrent incidents
issue: MolI/smonitor#52
status: active
opened: 2026-12-28
closed:
severity: high
verification: reproduced
area: [bundle, privacy]
guard:
normative:
blocked_by: []
supersedes: []
---

# Honor event-field redactions in bundle counts, rankings and recurrent incidents

**Reported** on 2026-12-28 during a review of private SMonitor `0f3f888`.
The original failure also reproduced on `dd33233`.

## What

Run in a fresh interpreter.

```python
import smonitor as sm

manager = sm.configure(
    handlers=[], capture_warnings=False, capture_logging=False, event_buffer_size=5
)
for _ in range(2):
    manager.emit("ERROR", "example", code="X-E1", source="sample.run", category="example")
bundle = sm.collect_bundle(redact_fields=["source", "code", "category"])
assert bundle["events"][0]["source"] == "***"
assert "sample.run" not in bundle["triage"]["events_by_source"]
```

On the original revision the second assertion fails. The same label survives
in the report and in both top-source lists. Code labels also survive in
fingerprint rows. The problem affects even captures without event rows.

## How

At `0f3f888`, `smonitor/bundle.py::_sanitize_report` handles resources but
leaves other grouped keys and rankings intact. The triage projection reuses
those values. Deferred summaries may also carry original fields in `extra`.

## Why

A reviewer choosing structured event omissions can still receive the
omitted label in an aggregate or a comparison.

## What was refuted

The directory event stream masks the source. Both the single-file and
directory metadata retain it. No catalog registration is required.
