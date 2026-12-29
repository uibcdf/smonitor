# Configuration

This page explains how SMonitor decides effective behavior in your library.

## The model

SMonitor selects one profile before applying its settings. An explicit
`configure(profile=...)` or CLI `--profile` wins over `SMONITOR_PROFILE`,
then the project file's `PROFILE` or `SMONITOR["profile"]`. A standalone
`PROFILE` selects the audience even without a matching `PROFILES` block.

The selected block overrides `SMONITOR` defaults. Environment settings then
override individual fields, followed by explicit arguments. With the example
below, `configure(profile="dev")` admits INFO. Setting `SMONITOR_LEVEL=ERROR`
raises that threshold until a call explicitly supplies another level.

## Python diagnostics

`enabled=False` and `manager.enabled = False` release SMonitor's Python
warning, logging and exception hooks. Re-enabling the manager applies the
configured capture flags. With `capture_warnings=False`, Python or the host
application handles warnings even when logging capture is enabled. If both
captures are enabled, warnings travel through `py.warnings`. Existing root
handlers retain control of logging output. With only warning capture enabled,
SMonitor uses its own warning hook. Python warning filters remain in effect.

## Recommended `_smonitor.py`

```python
PROFILE = "user"

SMONITOR = {
    "level": "WARNING",
    "trace_depth": 3,
    "capture_warnings": True,
    "capture_logging": True,
    "capture_exceptions": False,
    "show_traceback": False,
    "profiling": False,
    "strict_signals": False,
    "strict_schema": False,
    "event_buffer_size": 500,
    "handler_error_threshold": 5,
}

PROFILES = {
    "user": {"level": "WARNING", "show_traceback": False},
    "dev": {"level": "INFO", "show_traceback": True},
    "qa": {"level": "INFO", "show_traceback": True},
    "agent": {"level": "WARNING", "show_traceback": False},
    "debug": {"level": "DEBUG", "show_traceback": True},
}

ROUTES = [
    {"when": {"level": "ERROR"}, "send_to": ["console", "json"]},
]

FILTERS = [
    {"when": {"code": "MYLIB-W001"}, "rate_limit": "1/100@60"},
]
```

The route selects existing destinations by name. To send errors to a file,
install a JSON handler with an explicit path as shown in
[Handlers and routing](library-integrators/handlers-and-routing.md).
Strict validation identifies malformed handler entries by position.
Permissive file loading ignores an invalid handler list as a unit. Passing
an invalid handler directly to `configure` or `add_handler` raises `TypeError`.

## Rate limits

A `rate_limit` of `keep/total` lets the first `keep` of every `total` matching
events through to handlers. Each rule counts by code and source, or by message
for uncoded events. Only events that pass earlier filters reach a rule. With
`@seconds`, groups expire after more than that many seconds without reaching
the rule. The next event reaching policy evaluation clears those counters,
even if an earlier filter drops it. Events counted and denied by the rate
limit refresh that group's activity.

`smonitor --validate-config` and `strict_config` flag invalid fractions and windows in
`_smonitor.py`. In permissive mode, an invalid fraction skips the rate limit
and an invalid window falls back to the plain fraction.

## Repeated diagnostics

`duplicate_policy` with `emit_summary` or `emit_every_n` groups events by
fingerprint, level, and capture scope. For events without a code, the message
also identifies the group when capture permits text. An error that shares a
fingerprint with a warning starts its own group.

Duplicate suppression tracks the 1,024 most recently seen groups. Retiring
a group emits a summary of its suppressed events if any are pending. The next
occurrence of a retired group is delivered as a first event. With
`emit_every_n`, a `duplicate_every_n` of one or less lets every event through
without tracking groups.

With `warning_coalesce_window_s`, repeats refresh their warning group's
inactivity window. The next admitted event retires groups past that window.
Groups with suppressed repeats emit a summary with the retry details allowed
by capture policy.
Flushing summaries also removes expired groups and keeps active windows open.

## Activate catalog templates and contracts

Your runtime catalog should be loaded in `_smonitor.py` so there is a single
source of truth for CODES/SIGNALS:

```python
from mylib._private.smonitor.catalog import CODES, SIGNALS

# Optional local aliases for readability
CODES = CODES
SIGNALS = SIGNALS
```

This prevents drift where code IDs are emitted but templates are missing.

## Environment variables you will actually use

Common toggles during development:
- `SMONITOR_PROFILE`
- `SMONITOR_LEVEL`
- `SMONITOR_CAPTURE_WARNINGS`
- `SMONITOR_CAPTURE_LOGGING`
- `SMONITOR_STRICT_SIGNALS`
- `SMONITOR_STRICT_SCHEMA`
- `SMONITOR_EVENT_BUFFER`

## Practical advice

The Python logging bridge checks global enablement, the configured level and
source silences before formatting log messages.

- Keep `_smonitor.py` defaults conservative (`user` profile).
- Use runtime overrides in tests and CI (`dev` or `qa`).
- Use `strict_signals` in QA to catch catalog-contract drift early.
- Use rate limits for known repetitive warnings.

## Configuration anti-patterns

Do not:
- hardcode warning strings in scientific modules,
- duplicate template definitions in multiple files,
- use `except Exception: pass` around diagnostics emission.

## Next

Continue with [Integrating Your Library](integrating-your-library.md) for migration strategy in an existing codebase.
