# SMonitor public API and stabilization scope

This document defines the public API contract for `smonitor` and the expected behavior of each entrypoint.

## 0) Public API Freeze Target (1.0)

Symbols considered public for `1.0.0` stabilization:
- `smonitor.configure`
- `smonitor.emit`
- `smonitor.resolve`
- `smonitor.report`
- `smonitor.signal`
- `smonitor.get_manager`
- `smonitor.export_bundle`
- `smonitor.collect_bundle`
- `smonitor.integrations`

The original freeze target above is a subset of the current public exports.
The review for 1.0 must also cover the following groups in `smonitor.__all__`.

- Capture permissions and operation receipts use `CapturePolicy`,
  `CapturePolicyError`, `METADATA_ONLY`, `diagnostic_scope`, `get_capture_policy`
  and `observe_diagnostics`.
- Bounded support evidence uses `collect_identity_bundle` and `export_identity_bundle`.
- Saved-run comparisons use `compare_bundles` and `format_bundle_comparison_markdown`.

Review exports alongside the [public contracts](../tests/test_api_contract.py)
and [integration contracts](../tests/test_integrations_api_contract.py).
The development branch can contain additions awaiting their first release.

## 1) Public Functions

### configure(...)
Configure the global monitoring behavior.

```python
import smonitor

smonitor.configure(
    level='INFO',
    theme='rich',
    capture_warnings=True,
    trace_depth=3,
    show_traceback=True,
    profile='user',
    handlers=None,
    config_path=None,
    silence=['pint', 'networkx'],
)
```

Parameters
- `level`: global minimum severity for emitting events.
- `theme`: console theme or output style (`'rich'`, `'plain'`).
- `capture_warnings`: intercept `warnings.warn`.
- `trace_depth`: breadcrumb depth to include in output.
- `show_traceback`: include enhanced traceback when errors occur.
- `profile`: output/profile style (`'user'`, `'dev'`, `'qa'`, `'agent'`, `'debug'`).
- `handlers`: optional list of handler instances to override defaults.
- `config_path` selects the starting directory for discovery. The manager also accepts a file.
- `silence`: optional list of logger names (or prefixes) to ignore completely.

Behavior
- Idempotent: calling `configure` multiple times updates the global state.
- If no handlers are provided, a default console handler is created.
- Select the runtime profile before applying its project block. The environment
  and explicit arguments can still override individual fields.
- Disabling releases SMonitor-owned Python bridges. Re-enabling honors the
  saved flags. [Configuration precedence and capture](../docs/content/user/configuration.md)

Runtime configuration is mutated only through `smonitor.configure(...)` or the
active manager's `enabled` property. `get_manager().config` is a frozen
`ManagerConfig` value object intended for inspection, `dataclasses.replace`,
and `dataclasses.asdict`. Assigning to one of its fields raises
`FrozenInstanceError`, and container fields such as `silence` and
`profiling_hooks` are immutable tuples. Public configuration continues to
accept lists and copies them into the immutable value object.

### emit(level, message, *, source=None, extra=None, category=None, code=None, tags=None, correlation_id=None, preview_filtered=True)
Emit a raw diagnostic event.

```python
smonitor.emit('WARNING', 'Selection is ambiguous', source='molsysmt.select')
```

`Manager.emit` and `smonitor.emit` return previews by default for disabled
and below-threshold calls. With `preview_filtered=False` those calls return
`{}` and skip preview construction. Capture-policy validation still applies.
Silenced sources retain their existing behavior.
[Filtered event costs](implementation_plan.md#filtered-event-cost)

### Analyze selected calls

`smonitor.profiling.discover_calls(packages, *, metric="wall", limit=10,
max_candidates=512, max_events=100000, max_depth=128, tool_id=3)` collects
eligible synchronous Python entries on the calling thread. After exit,
`report()` returns `smonitor.call-discovery@1`, `write_html(path)` creates
a local Sentinel page and `targets()` supplies the selected code objects
for a separate observation in the same interpreter. An incomplete scan
withholds the selection. Review the names before sharing any report.
[Discovery example and limits](../docs/content/developer/observation.md#discover-functions-by-package)

`smonitor.profiling.observe_calls` accepts `track_dependencies=True` to
aggregate selected parents and targets and `workload_id` for a comparable
scope. Both fields are optional. The default observation and regular
signal and span collection retain their existing schemas. The default
`mode="timings"` records elapsed and thread CPU time per call. Select
`"wall"`, `"cpu"` or `"counts"` to collect only elapsed time, only thread
CPU time or neither. All modes count calls. Disabled per-call clocks are
null on functions and dependencies in `smonitor.call-observation@1`.

`smonitor.profiling.analyze_bottlenecks(observation, *, previous=None,
metric=None, limit=10)` accepts closed observation reports or local JSON
paths. This is an offline query. Its result uses
`smonitor.bottlenecks@1`. Target rankings use selected-exclusive times.
Dependency rankings use inclusive times. The first available metric in
the order `wall`, `cpu`, `calls` is the default. Match the capture mode
between observations. Check `status` before reading
either ranking and use the independent workload output for correctness.
[Collection example](../docs/content/developer/observation.md#find-repeated-work-in-sentinel)
and [result semantics](../docs/content/user/audit-cli.md#find-bottlenecks-in-selected-calls).

### Compare two saved attempts

```python
from smonitor.guidance import compare_attempt_guidance

result = compare_attempt_guidance(
    "session.json", "rules.json",
    previous_correlation_id="attempt-42", correlation_id="attempt-43",
    allowed_cause_codes={"MYLIB-UNIT-001"},
)
```

Supply `previous_path` for a separate earlier bundle. Optional `events_path`
and `previous_events_path` specify the corresponding event files. The
application can pass `retry_check="passed"` or `retry_check="failed"`
after verifying the result. The [comparison schema and evidence limits](../docs/content/user/audit-cli.md#compare-a-failure-and-a-retry)
apply to both Python and CLI output. Single-attempt queries continue to use
`evaluate_bundle_guidance` and `smonitor.bundle-guidance@1`.

### resolve(message=None, *, code=None, extra=None, profile=None)

`profile` selects an audience without changing runtime policy. `safe_extra` can
declare approved primitive fields in an active diagnostic capture scope.
Resolve a message and hint from a code or template without emitting an event.

```python
msg, hint = smonitor.resolve(code='MSM-ERR-001', extra={'arg': 'x'})
```

### observe_diagnostics(...)

Enter the scope with an opaque `operation_id` and approved `providers`.
The yielded object's `snapshot()` returns a detached receipt with bounded
catalog fields, overflow and coverage. Observation follows aggregation,
filters and routing and precedes handler callbacks. Caller-approved source
labels can include an exception's emission-only source.
[Scope, coverage and cleanup](../docs/content/user/library-integrators/scoped-capture.md#observe-one-operation)

### report()
Return a session report.

```python
summary = smonitor.report()
```

Session totals include `calls_total`, `warnings_total` and `errors_total`.
The optional `event_retention_failures` counts failed attempts to copy an
event into enabled history. `events_buffered` and event breakdowns describe
the retained window. Incident rows, `manager.recent_events(limit)` and
collected bundles can be edited without writing back into retained history.

### compare_bundles(current_path, previous_path)
Rich-bundle comparisons report code and fingerprint deltas and a
`slow_signal_delta`. When either input redacts a code or fingerprint,
`redacted_fields` names the unavailable dimensions and the corresponding
results are empty. Identity-only comparisons have a separate schema and
include the selection coverage from each input.

## 2) Decorators

### @signal
Wrap a function to automatically push a context frame.

```python
from smonitor import signal

@signal(tags=["io"], exception_level="ERROR")
def load_file(path):
    ...
```

Parameters
- `tags`: List of strings for categorizing the call (e.g. `["io", "parser"]`).
- `exception_level`: Severity level for exceptions raised within the function (default: `"ERROR"`). Use `"DEBUG"` for exploratory functions that may fail normally.

Behavior
- Pushes a breadcrumb frame on entry.
- Pops the frame on exit.
- If an exception is raised, emits an error event and re-raises.

### Probing Semantics
Exploratory predicates (`is_form`, `is_item`, `is_quantity`, `is_unit`) should
emit expected misses at `DEBUG` level only.

- Expected probe miss: `DEBUG` (telemetry), typically with a code/tag such as
  `*-DBG-PROBE-*`.
- Recoverable anomaly requiring user attention: `WARNING`.
- Operation failure that prevents requested output: `ERROR`.

In `user` profile, expected probe misses should not be surfaced as actionable
errors.

## 3) Integration Tools

Standard base classes and helpers for library developers (available in `smonitor.integrations`).

### CatalogException & CatalogWarning
Base classes that automatically hydrate messages and hints from a catalog using a `catalog_key`.

Instances retain the structured state they were built from:

- `code` — the resolved catalog code.
- `extra` — the merged structured fields used for interpolation.
- `raw_message` — the `message=` argument as supplied, before resolution.
- `message` — the fully rendered text (also `str(instance)`).

Catch sites should branch on `code` and read `extra` rather than pattern-match
the rendered English message.

### DiagnosticBundle
A container initialized with a catalog, metadata, and package root. It provides `warn`, `warn_once`, and `resolve` helpers tailored for a specific library.

`warn(instance)` re-emits through the catalog using the instance's own `extra`,
so a template may interpolate its own placeholders. Explicit `extra=` passed to
`warn()` takes precedence over the instance's fields. For string callers,
`{message}` still receives the supplied string.

## 4) Configuration Discovery

`_smonitor.py` files can be placed at a project root and auto-loaded by `smonitor.config.discovery`.

Start with the [packaged template](../smonitor/templates/_smonitor.py).
The accepted top-level declarations are `SMONITOR`, `PROFILE`, `PROFILES`,
`ROUTES`, `FILTERS`, `CODES` and `SIGNALS`. Use `smonitor --validate-config`
to check the selected project.

## 4) Minimal Console Output

Example line format:
```
MOLSYSMT | WARNING | selection.py:42 | Selection string is ambiguous | [molsysmt.select -> arg_digest]
```

## 5) Compatibility and Fallback
- If `smonitor` is not configured, `@signal` should be a near-no-op.
- All bridges (warnings/logging/exceptions) must be reversible.
- Avoid imports of heavy optional dependencies at module top-level.


## Profiling-oriented signal options

`@signal` now supports optional profiling-oriented context:

- `tags=[...]` to classify calls in timeline/report outputs,
- `extra_factory=...` to attach structured per-call context to timeline entries and derived events,
- opt-in slow-signal events when `slow_signal_ms` is configured.
- Human-readable handlers (`console`, `file`) may truncate large structured payload fragments for `qa`, `dev`, and `debug` profiles. This does not alter the routed event payload or JSON handler output.

- `smonitor.integrations.context_extra(...)` builds stable structured payloads for common diagnostic fields without repeating the same key assembly in each library.
- `context_extra(...)` also reserves canonical retry/causal fields for cross-library QA payloads: `retry_attempt`, `retry_max`, `retry_exhausted`, `retry_delay_s`, `failure_class`, `last_failure_reason`, `cause_exception_type`, `cause_code`, and `causal_chain`.
- `context_extra(...)` also reserves additive classification/decision fields: `incident_kind`, `severity`, `priority`, `diagnostic_confidence`, `recommended_action`, `next_step`, `retryable`, and `support_needed`.
- `context_extra(...)` also supports canonical `evidence`, intended for compact structured facts such as `expected`, `observed`, `resource`, `operation`, or other decision-grade support data.

- `report()` now includes `events_by_code`, `events_by_category`, and `slow_signals_recent` to support QA triage without scanning raw event streams.
- Events now also carry a stable `fingerprint` derived from `code`, `source`, `exception_type`, and selected structured-context keys; `report()` and bundle triage expose `events_by_fingerprint`.
- Events also carry additive runtime identifiers: `run_id`, `session_id`, and optional `correlation_id`.
- Events now also carry an additive `human_summary` block with concise, stable human-facing fields: `level`, `code`, `message`, `source`, `hint`, `recommended_action`, and `next_step`.
- Bundle exports mirror this information under `triage`.

- Repeated transient warnings can be coalesced with `warning_coalesce_window_s`; suppressed duplicates are summarized in `report()` and bundle triage output.
- Coalesced warning windows also emit a final summary event (`SMONITOR-WARNING-COALESCED`) when the window is finalized so CI/event streams can retain the aggregate retry outcome.
- More general duplicate handling is now available via `duplicate_policy` keyed by incident fingerprint. The initial supported policies are `emit_summary` and `emit_every_n`, with summarized duplicates exposed in `report()["duplicate_summaries"]` and bundle triage output.
- `report()` and bundle triage now also expose compact operational summaries: `top_codes`, `top_sources`, `top_fingerprints`, `most_noisy_resources`, `most_expensive_entries`, `most_expensive_tags`, `blocking_incidents`, `actionable_incidents`, and `recurrent_incidents`.

- `JsonHandler` now emits a `normalized` payload section with stable machine-oriented fields (`level`, `message`, `source`, `code`, `category`, `exception_type`, `tags`, plus selected structured-context keys).
- The normalized payload now promotes canonical retry/causal keys as first-class machine-readable fields.
- The normalized payload also promotes the canonical classification/decision keys so agents and QA tooling do not need to parse hints/prose.
- The normalized payload also promotes canonical `evidence` directly, so support bundles and QA tooling can consume structured facts without ad hoc parsing.
- The normalized payload also mirrors `human_summary`, keeping the concise human-facing summary explicit without forcing downstream tools to reconstruct it.
