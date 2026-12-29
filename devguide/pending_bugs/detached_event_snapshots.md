---
summary: Detach diagnostic snapshots from mutable retained history
issue: MolI/smonitor#54
status: active
opened: 2026-12-28
closed:
severity: medium
verification: reproduced
area: [core, bundle, reporting]
guard:
normative:
blocked_by: []
supersedes: []
---

# Detach diagnostic snapshots from mutable retained history

**Reported** on 2026-12-28 during a review of private SMonitor `0f3f888`.
The original failure also reproduced on `dd33233`.

## What

Run in a fresh interpreter.

```python
import smonitor as sm

manager = sm.configure(
    handlers=[], capture_warnings=False, capture_logging=False, event_buffer_size=5
)
manager.emit("ERROR", "example", code="X-E1", extra={"options": {"n": 1}})
sm.collect_bundle()["events"][0]["extra"]["options"]["n"] = 9
sm.report()["blocking_incidents"][0]["code"] = "CHANGED"
assert manager.recent_events()[0]["extra"]["options"]["n"] == 1
assert sm.report()["events_by_code"] == {"X-E1": 1}
```

Both checks fail independently. Changing one response changes future evidence.

## How

At `0f3f888`, `Manager.recent_events` in `smonitor/core/manager.py`
returns a new list of retained dictionaries. Incident lists reference those
same dictionaries. A shallow event copy still shares nested payloads.

## Why

Editing a returned snapshot can rewrite local history and disagree with
previously computed fingerprints, even for an unrelated reader.

## What was refuted

The input is copied on retention. The alias is introduced on read, even
without a handler or a custom payload.
