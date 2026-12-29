---
summary: Keep failed event retention from interrupting diagnostic delivery
issue: MolI/smonitor#53
status: active
opened: 2026-12-28
closed:
severity: high
verification: reproduced
area: [core, buffering]
guard:
normative:
blocked_by: []
supersedes: []
---

# Keep failed event retention from interrupting diagnostic delivery

**Reported** on 2026-12-28 during a review of private SMonitor `0f3f888`.
The original failure also reproduced on `dd33233`.

## What

Run in a fresh interpreter.

```python
import smonitor as sm

manager = sm.configure(
    handlers=[], capture_warnings=False, capture_logging=False, event_buffer_size=5
)
from threading import Lock
manager.emit("WARNING", "example", extra={"opaque": Lock()})
```

With history enabled this raises TypeError after delivery.

## How

At `0f3f888`, `Manager._record_event` in `smonitor/core/manager.py` calls
`deepcopy` after dispatch. Payloads can contain locks or custom copy hooks.

## Why

Enabling a bounded support history can interrupt the application, including
error handling. Losing evidence silently would also mislead operators.

## What was refuted

With zero buffer capacity the same event returns. The reproducer uses
no handler. Handler failure accounting cannot cover this case.
