# Handlers and Routing Patterns

This page gives practical guidance for choosing handlers and routing events in
a host library.

## Handler roles

- `console`: interactive diagnostics for users and developers.
- `file`: durable plain-text logs for local debugging.
- `json`: machine-readable stream for QA pipelines and tooling.
- `memory` retains events delivered to that handler for direct inspection.

The manager maintains a separate buffer for reports and support bundles.
Set `event_buffer_size` to bound it even when no memory handler is installed.

## Skip previews for frequent probes

By default `emit()` returns a preview even for a diagnostic below the
configured level. If a probe discards that return value, it can skip
building the preview.

```python
import smonitor

smonitor.emit(
    "DEBUG", "", code="MYLIB-DBG-LOOKUP", source="mylib.lookup",
    preview_filtered=False, bootstrap_policy=False,
)
```

With `preview_filtered=False`, disabled or below-threshold calls return
`{}` before rendering the catalog message, walking frames or building a
fingerprint. Capture restrictions and validation of approved facts still
apply. Admitted events retain their ordinary routing and aggregation.
The returned dictionary alone cannot confirm handler delivery.

## Minimal production baseline

For most libraries:
- `console` for user-facing feedback,
- `json` for QA/automation pipelines,
- a bounded event buffer for support bundles.

## Example configuration

In an application's `_smonitor.py`, supply handler instances with a callable
`handle(event, profile=...)`. Use their names in `send_to`. The application
chooses the JSON path and is responsible for protecting diagnostic files.
With this example, `smonitor.configure(strict_config=True)` sends warnings
to the console and errors to both the console and `events.jsonl`.

```python
from smonitor.handlers import ConsoleHandler, JsonHandler

SMONITOR = {
    "handlers": [ConsoleHandler(), JsonHandler("events.jsonl")],
    "event_buffer_size": 500,
}

ROUTES = [
    {"when": {"level": "ERROR"}, "send_to": ["console", "json"]},
    {"when": {"level": "WARNING"}, "send_to": ["console"]},
]

FILTERS = [
    {"when": {"code": "MYLIB-W001"}, "rate_limit": "1/100@60"},
]
```

## Routing principles

1. Keep `ERROR` events in both human and machine channels.
2. Apply rate limits only to repetitive non-critical warnings.
3. Avoid dropping events that are part of published contracts.
4. Keep routing deterministic so CI and local runs are comparable.

## One-time user notices

For an opt-in warning code, set `user_console_once = True` in its `CODES` entry.
SMonitor presents the warning once per routed code and manager on a console
in the `user` profile. The level and catalog flag are checked after routing.
A successful console delivery records the code. A failed or interrupted
delivery allows a later warning to be presented. Replacing the console or
switching profiles keeps the delivery history.

Use this flag when the same user action applies across callers, such as
installing a missing optional dependency. The original warning events remain
available to observers, the event buffer, non-console handlers and consoles in
other profiles. Application thresholds, routing and aggregation still apply.

## Failure behavior

If one handler fails, SMonitor should still attempt delivery to remaining
handlers. Validate this in QA with a degraded-handler test case.
When `handler_error_threshold` is reached, SMonitor records the fault and
degradation warning in the manager report. It also issues a Python
`RuntimeWarning` under ordinary warning filters. A filter that promotes that
warning to an exception does not interrupt the original `emit()` call.

When a handler or observer emits a diagnostic, dispatch skips callbacks already
active on that thread. The nested event still follows normal routing and buffer
retention. This also applies when a handler sends a record through the Python
logging bridge.

## Validation checklist

- representative warnings appear once in console;
- machine stream receives expected `code` and `signal`;
- bundle export includes expected recent events;
- repetitive noise is reduced by policy, not by deleting diagnostics.
