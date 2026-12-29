# smonitor Developer Guide

## Purpose
`smonitor` centralizes logs, warnings, errors, and telemetry across the UIBCDF ecosystem. It provides a single configuration surface, a consistent event model, and rich, traceable output for developers and users.

## Design Goals
- Single point of configuration for diagnostics across sibling libraries.
- Traceability via a call-chain context (breadcrumbs).
- Rich, human-friendly output with optional structured logs.
- Symmetry with `arg_digest` and `dep_digest` through a `@signal` decorator.
- Zero-surprise behavior: opt-in with graceful fallback when disabled.
- Configuration discovery via `_smonitor.py` in project roots.
- Policy-driven routing and filtering of events (Policy Engine).
- Profile-based communication styles (user/dev/qa/agent/debug).

## Architecture Overview
```
smonitor/
  core/
    manager.py      # Global engine (singleton dispatcher)
    capture.py      # Permissions and approved metadata per context
    observation.py  # Selected catalog receipts per operation
    reporting.py    # Event and timing summaries
    snapshots.py    # Copy retained payloads and detach selected public rows
    levels.py       # Shared severity ordering
    decorator.py    # @signal decorator
    context.py      # Context stack + breadcrumb metadata
  emitters/
    logging.py      # Logging bridge
    warnings.py     # warnings bridge
    exceptions.py   # exception bridge
  handlers/
    console.py      # Rich terminal output
    file.py         # Text file output
    json.py         # Structured output
  config/
    discovery.py    # Auto-load _smonitor.py rules
  policy/
    engine.py       # Policy Engine (routing/filtering/transforms)
```

## Event Model
All events emitted by smonitor should normalize to a single payload shape:
- `level` can be DEBUG, INFO, WARNING, ERROR or CRITICAL.
- `source`: library or module name
- `message`: human-readable text
- `context`: call-chain and metadata from `context.py`
- `extra`: structured dict for domain-specific data
Optional fields:
- `category`, `code`, `library`, `exception_type`, `event_id`, `tags`

## Core Components

### 1) core.manager
Singleton responsible for:
- runtime configuration state
- registering handlers
- routing events to handlers
- reading the active context stack
- evaluating policy rules and profiles

### 2) core.context
- Uses `contextvars` to store a per-task call-chain
- Each frame contains: function name, module, args summary (optional), timestamp, tags, and optional structured extra context
- Push/pop occurs via `@signal`

### 3) core.decorator (@signal)
- Wraps a function, pushing a context frame at entry and popping on exit
- Captures exceptions and emits error signals before re-raising
- Provides minimal overhead when smonitor is disabled

### 4) Operation receipts and reports

Observation uses the active task context. The manager offers a selected
catalog event after filters and routing, before dispatch. A handler can
emit another event without feeding it back into itself. Reports aggregate
a snapshot of retained events, including events that a filter kept out of
dispatch. [Event model](event_model.md)

## Emitters

### Warning bridge (emitters.warnings)
Capture warnings directly when only warning capture is selected. With both
bridges selected, Python sends them through `py.warnings`. A catalog replay
preserves Python warning behavior without duplicating the structured event.

### Logging bridge (emitters.logging)
Install a handler only on a root logger without existing handlers. Disabling
the manager releases owned hooks. Reconfiguration preserves hooks replaced
by the application.

### Exception bridge (emitters.exceptions)
- Optional `sys.excepthook` integration for unhandled exceptions
- Attach call-chain context for top-level crashes
 
## Policy Engine
- Declarative routing/filtering/transforms applied after normalization and before handler dispatch.
- Uses `when` matchers on event fields (level/source/code/category/tags/etc.).
 
## Profiles
- Profiles define communication style: `user`, `dev`, `qa`, `agent`, `debug`.
- Runtime `configure(profile=...)` overrides environment variables and `_smonitor.py`.

## Handlers

### Handler Priority
Applications can supply handler instances explicitly. Otherwise the console theme selects the default handler.

### console handler
- **RichConsoleHandler**: Uses `rich` for elegant panels (user profile) and structured audit reports (dev/qa/debug profiles). Includes icon-driven gravity indicators and call-chain breadcrumbs.
- Fallback plain formatting when `rich` is unavailable.

### file handler
- Plain-text logs, optionally JSON lines
- Rotation is external or optional

### json handler
- Structured event output for telemetry or external ingestion

## Configuration API

### Project Configuration Location
The project configuration file (`_smonitor.py`) must always reside in the package root (e.g., `molsysmt/_smonitor.py`). Configurations in submodules are not permitted to ensure a single source of truth per library.

### configure(...)
Expected API signature:
```
smonitor.configure(
    level='INFO',
    theme='rich',
    capture_warnings=True,
    trace_depth=3,
    show_traceback=True
)
```

### report()
- Returns a diagnostic summary of the session
- Counts calls, warnings, errors, and optional performance metrics
- Includes timing summaries by function, by module, and by signal tag when profiling is enabled

## Integration Strategy

### Phase 1: Core MVP
- Implement manager, context, decorator
- Basic console handler
- Simple warning/logging bridges

### Phase 2: Ecosystem integration
- Add `@signal` to key entrypoints in arg_digest and dep_digest
- Provide `_smonitor.py` in each library to customize hints and formatting

### Phase 3: MolSysMT adoption
- Replace `msm.config.setup_logging()` with `smonitor.configure()`
- Ensure deprecation warnings route through smonitor

### Phase 4: Documentation
- Auto-generate tables of monitored functions
- Provide examples and best practices

## Compatibility Notes
- If smonitor is not configured, `@signal` should be a near-no-op.
- Avoid importing optional dependencies at top-level.
- Keep event payloads stable for tooling and tests.

## Suggested Development Checklist
- [x] Implement core manager and context stack
- [x] Implement @signal decorator
- [x] Implement warnings bridge
- [x] Implement logging bridge
- [x] Add exceptional console handler with rich
- [x] Add file and json handlers
- [x] Write smoke tests for context propagation
- [x] Integrate with dep_digest and arg_digest
- [x] Add docs and usage examples
- [x] Add API and integrations contract tests
- [x] Add package smoke checks in QA CI


## Slow-signal events

SMonitor can emit opt-in slow-signal events from the `@signal` decorator when a call exceeds a configured threshold.
These events complement sampled profiling: they are intended for developer and QA triage and carry the same structured context used by signal timeline entries.

## Human-readable handler truncation

Console and file handlers now apply profile-aware truncation to large structured payload fragments so QA and developer output remains actionable without flooding the terminal or log line.
Machine-oriented outputs keep the original event payload.
