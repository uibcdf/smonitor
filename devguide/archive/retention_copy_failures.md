---
summary: Keep failed event retention from interrupting diagnostic delivery
issue: MolI/smonitor#53
status: resolved
opened: 2026-12-28
closed: 2026-12-28
severity: high
verification: reproduced
area: [core, buffering]
guard: tests/test_hardening.py::test_event_retention_failure_preserves_delivery_and_history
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

## Resolution

Commit `e8b7904` isolates ordinary copy failures after delivery. The
manager counts lost copies for the current history generation and keeps
the previous row. A later successful write still replaces that row normally.
The guard checks a real lock, delivery count, preserved history, error
totals, distinct handler accounting and subsequent recovery. Additional
tests preserve the original exception, propagate interrupts and distinguish
failed retention from an empty buffer in Sentinel. Commit `75b595f` uses
the same strict retention policy in the optimized copier.
