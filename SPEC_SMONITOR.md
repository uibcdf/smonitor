# SMonitor product specification

## Development scope

SMonitor provides catalog diagnostics, scoped capture, profiling and local
evidence for scientific Python. Applications own their output and verbosity.
Providers register stable codes and signals. The runtime requires only the
Python standard library. Optional renderers and integrations stay optional.

The [public release](https://github.com/uibcdf/smonitor/releases/tag/0.23.0)
and the internal `0.27.0` checkpoint have different capabilities. Use the
[changelog](CHANGELOG.md) for unreleased changes and the
[implementation plan](devguide/implementation_plan.md) for pending validation.

| Current capability | Contract and limits |
| --- | --- |
| Diagnostic delivery | [Configuration](docs/content/user/configuration.md) selects the audience and level. Native hooks follow capture settings. [Routing](docs/content/user/library-integrators/handlers-and-routing.md) selects existing handlers by name. |
| Operation evidence | [Scoped capture](docs/content/user/library-integrators/scoped-capture.md) limits collection at the source. The opt-in observer retains selected catalog metadata after policy and records interruptions or overflow. |
| Reports and support | The [event model](devguide/event_model.md) separates incoming severity counts from retained, routed incidents. Review rich bundles before sharing. Prefer approved identity fields when the consumer needs only a comparison. |
| Sentinel | [Saved-run reports and history](docs/content/user/bundles-and-export.md) support local comparisons, guidance, atomic checkpoints and profiling policies. Incomplete evidence is a separate outcome. A hosted public dashboard and automatic remote triage remain proposals. |

The [API review](devguide/api.md) and [release criteria](devguide/README.md#operational-stabilization-plan-toward-100)
govern stabilization. The versioned drafts below preserve earlier design
decisions. Their proposed schemas, integrations and release gates apply to
the milestones that named them.

## 1. Goals

A single scientific call can pass through multiple libraries. For example,
a distance conversion in MolSysMT may involve ArgDigest and PyUnitWizard.
SMonitor lets the application select a consistent audience across that call,
trace a diagnostic to the operation that triggered it and compare the
failure with a corrected attempt. The scientific result and the original
exception remain under the caller's control.

## 2. Architecture

The runtime separates capture, dispatch, delivery and reporting.

```
smonitor/
  core/
    manager.py      # Global dispatcher and bounded state
    capture.py      # Task-local collection permissions
    observation.py  # Operation-scoped catalog receipts
    reporting.py    # Event and timing summaries
    decorator.py    # The @signal decorator logic
    context.py      # Call-stack and execution metadata (The Breadcrumbs)
  emitters/
    logging.py      # Integration with Python's standard logging
    warnings.py     # Interceptor for warnings.warn()
    exceptions.py   # Exception enhancement and coordination logic
  handlers/
    console.py      # Rich terminal output (colors, tables, source code)
    file.py         # Standard logging output to disk
    json.py         # Structured data for automated audits and telemetry
  config/
    discovery.py    # Auto-resolves _smonitor.py in project roots
    __init__.py     # Project validation and profile selection
  policy/
    engine.py       # Filtering, transformations and routing
  bundle.py         # Support exports and comparisons
  cli.py           # CLI for config validation and reports
  validation.py     # Event schema validation (dev/qa)
  docs_utils.py     # Utilities to render CODES/SIGNALS tables
```

---

## 3. Public API

### 3.1 The `@signal` Decorator
The primary way to connect a function to the diagnostic system.

```python
from smonitor import signal

@signal
def my_function(item, selection='all'):
    # This function is now monitored. 
    # Any log, warning, or error inside (even in dependencies) will be tagged with this context.
    ...
```

### 3.2 Global Configuration
Applications set the process defaults through `configure`.

```python
import smonitor

smonitor.configure(
    level='INFO',          # Global verbosity
    theme='rich',          # Use colors, tables, and enhanced formatting
    capture_warnings=True, # Respect Python warning filters
    trace_depth=3,         # How many levels of parent-calls to show
    show_traceback=True,   # Enhanced error context
    profile='user',        # Output profile: user/dev/qa/agent/debug
    profiling=False,       # Attach duration to context frames
    strict_signals=False   # Enforce SIGNALS contracts in dev/qa
)
```

---

## 4. Key Features

### 4.1 Nested Traceability (The "Breadcrumb" Trail)
When an event occurs, `smonitor` reports the path of execution:
`[molsysmt.convert] -> [arg_digest] -> [pyunitwizard] | ERROR: Invalid Unit`

### 4.2 Standardized Warning Redirection
Python warning filters and application logging handlers remain in control.
When both warning and logging capture are enabled, the bridge uses
`py.warnings`. With only warning capture enabled, SMonitor installs its
own warning hook. Disabling monitoring releases the bridges it owns.

### 4.3 Telemetry and health reports

`smonitor.report()` returns a dictionary. The report counts retained events
by code, source and fingerprint and includes timing series when available.

```python
report = smonitor.report()
print(report["warnings_total"], report["events_buffered"])
```

### 4.5 Optional Profiling
When enabled (`profiling=True`), each context frame includes a `duration_ms` field
with the function execution time. This is lightweight and intended for QA/dev profiling,
not full performance analysis.

### 4.6 Profile-Aware Messaging (CODES)
Libraries can define `CODES` in `_smonitor.py` to provide profile-specific messages and hints.
If an event is emitted with a `code` and an empty `message`, smonitor fills it from `CODES`.

**Catalog pattern:** libraries can keep `CODES`, `SIGNALS`, and metadata in
`mylib/_private/smonitor/catalog.py` (plus optional `meta.py`) and load them in
`mylib/_smonitor.py`.

### 4.7 Event Schema Validation (dev/qa)
In `dev` and `qa` profiles, smonitor validates event schema and attaches a `schema_warning`
if required fields are missing or invalid.

### 4.8 Catalog Generation
Smonitor can render simple tables of `CODES` and `SIGNALS` for docs (optional tooling).

### 4.9 Profiling Extensions
Profiling can be enhanced with:
- **Sampling** (`profiling_sample_rate`)
- **Timeline buffer** (`profiling_buffer_size`)
- **Spans** for manual blocks
- **Export** to JSON/CSV

### 4.10 Local Bundles (Privacy‑first)
Smonitor can export local bundles for reproducible diagnosis:
- `smonitor export --out smonitor_bundle`
- Bundles include config, policy, codes/signals, report, and recent events
- Event buffering is configurable via `event_buffer_size`

### 4.4 Symmetry with the "Digest" family
`smonitor` will automatically find a `_smonitor.py` file in the package root to load library-specific diagnostic rules, hints, and formatting preferences.

---

## 5. Integration evidence

The [collective evidence pack](devguide/collective_evidence_pack.md) records
the tested providers, commits and workload. Each application owns acceptance
of newer provider versions.

## Design history

## 5.1 0.11 Release Gates (Pre-1.0)

Before `1.0.0`, `0.11.x` focuses on stabilization with explicit gates:
- test gate: full `pytest` suite in clean env,
- docs gate: Sphinx build without broken references,
- package gate: wheel/sdist build + install/import smoke checks,
- API gate: contract tests for exported public symbols,
- ecosystem gate: smoke checks in integrated sibling libraries.

---

## 6. Future Ideas

- **Live Dashboard**: A tiny web or terminal dashboard showing real-time execution signals and library health.
- **AI-Agent Instructions**: Export signals as machine-readable instructions for LLM agents to better debug the library state.
- **Performance Profiling**: Combine diagnostics with time-tracking to identify bottlenecks in the call-stack without heavy external profilers.
- **CLI & Env Controls**: Provide a lightweight CLI and environment variables to toggle profiles and validate configuration.
- **Pyproject Metadata (Future)**: Allow projects to declare smonitor metadata in `pyproject.toml`, e.g. `[tool.smonitor] doc_url/issue_url/api_url`, and have smonitor auto-load these into `extra` for messaging.
- **Telemetry & Sentinel (Opt‑in)**: A privacy‑first telemetry client (opt‑in) that can export local bundles and optionally send anonymized reports to a central “Sentinel” dashboard. Includes safe schemas, rate limiting, and LLM triage on aggregated data.
- **AI Support & Repair (Opt‑in)**: Agent/LLM workflows consume structured smonitor outputs (CODES/SIGNALS, bundles) to triage issues, suggest fixes, and open PRs with guardrails and human review.

### Historical proposal for a hosted Sentinel service

**Goal:** allow users and developers to opt‑in to anonymous diagnostics and a public status dashboard.

**Local‑first workflow**
1. Users run `smonitor export` to generate a local bundle.
2. Users decide whether to share the bundle.
3. Developers use the bundle to reproduce/triage issues.

**Opt‑in telemetry workflow**
1. User explicitly enables telemetry (`telemetry=True` + `telemetry_url`).
2. Smonitor sends **safe schema** events only (no raw data by default).
3. Sentinel aggregates and deduplicates.
4. Dashboard shows health trends by library/version.

**Developer usage**
- Use `CODES`/`SIGNALS` so telemetry is actionable.
- Monitor top codes and regressions.
- Link codes to docs/FAQ to reduce support load.

**User usage**
- See public health status before upgrading.
- Opt‑in for better support without filing issues manually.

---

> **Tagline:** `smonitor` — The precision telemetry system for the scientific Python stack.

---

# 0.2 (Draft) — Expanded Design Skeleton

**Status:** DRAFT  
**Notes:** This section extends 0.1 without breaking the original vision. It formalizes configuration discovery via `_smonitor.py`, profiles, and a policy engine, and introduces a communication style guide for user-facing messages.

## 1. Configuration Sources and Priority

Configuration can be provided by multiple sources. Higher priority overrides lower priority:

1. **Runtime call**: `smonitor.configure(...)`
   - Optional `config_path` allows loading a package-level `_smonitor.py`.
   - `smonitor.integrations.ensure_configured(package_root)` supports auto-config for libraries.
2. **CLI arguments**: `--profile dev`, `--level INFO`, etc.
3. **Environment variables**: e.g., `SMONITOR_PROFILE=dev`
4. **Project file**: `_smonitor.py` at project root
5. **Internal defaults**

The active profile may be changed at runtime, and must override `_smonitor.py`.
Precedence is: runtime `configure()` > environment variables > `_smonitor.py`.

## 2. `_smonitor.py` Schema (Project Root)

Every library in the ecosystem can define `_smonitor.py` in its root. This file declares preferences and rules; `smonitor` decides the final output.

```python
# _smonitor.py

PROFILE = "user"  # Default profile for this project

SMONITOR = {
    "level": "WARNING",
    "trace_depth": 3,
    "show_traceback": False,
    "capture_warnings": True,
    "capture_logging": True,
    "strict_config": False,
}

PROFILES = {
    "user": {
        "level": "WARNING",
        "show_traceback": False,
    },
    "dev": {
        "level": "INFO",
        "show_traceback": True,
    },
    "qa": {
        "level": "INFO",
        "show_traceback": True,
    },
    "agent": {
        "level": "WARNING",
        "show_traceback": False,
    },
    "debug": {
        "level": "DEBUG",
        "show_traceback": True,
    },
}

# Environment variables
# SMONITOR_PROFILE, SMONITOR_LEVEL, SMONITOR_TRACE_DEPTH,
# SMONITOR_CAPTURE_WARNINGS, SMONITOR_CAPTURE_LOGGING,
# SMONITOR_CAPTURE_EXCEPTIONS, SMONITOR_SHOW_TRACEBACK,
# SMONITOR_ARGS_SUMMARY, SMONITOR_PROFILING, SMONITOR_STRICT_SIGNALS,
# SMONITOR_PROFILING_BUFFER, SMONITOR_PROFILING_SAMPLE, SMONITOR_EVENT_BUFFER,
# SMONITOR_STRICT_CONFIG

# Policy Engine rules (routing + filtering)
ROUTES = [
    {"when": {"level": "WARNING", "source_prefix": "molsysmt.select"},
     "send_to": ["console", "json"]},
]

FILTERS = [
    {"when": {"code": "MSM-W010"}, "rate_limit": "1/100"},
    {"when": {"level": "INFO"}, "sample": 0.1},
]

# Message metadata (user/dev/qa/agent hints)
CODES = {
    "MSM-W010": {
        "title": "Selection ambiguous",
        "user_message": "The selection is ambiguous.",
        "user_hint": "Use a more specific selection.",
        "dev_hint": "Use explicit selectors.",
    },
}

# CLI
# smonitor --validate-config
# smonitor --check --check-level WARNING --check-code MSM-W010 --check-source molsysmt.select
# smonitor --profile dev --report

# Optional: signal contracts for docs/tests
SIGNALS = {
    "molsysmt.select": {
        "warnings": ["MSM-W010"],
        "errors": ["MSM-E120"],
        "extra_required": ["selection"],
    }
}
```

## 3. Policy Engine

The policy engine applies declarative rules to events **after** normalization and **before** handler dispatch. It can:

- route events to handlers,
- filter or rate-limit repetitive events,
- transform or enrich event fields.

### 3.1 Rule Format: `when`

`when` supports exact matches and operators. Supported keys:

- `level`, `source`, `source_prefix`, `category`, `code`, `tags`, `exception_type`, `library`

Operators:

- `eq` (default), `in`, `prefix`, `contains`, `regex`

Examples:

```python
{"when": {"level": "WARNING", "source_prefix": "molsysmt.form"}}
{"when": {"code": {"in": ["MSM-W010", "MSM-W011"]}}}
{"when": {"category": {"regex": ".*Dep.*"}}}
{"when": {"tags": {"contains": "io"}}}
```

## 4. Communication Style Guide (By Profile)

### 4.1 Global rules
- Always explain **what happened** and **how to fix it**.
- No blame; messages should feel helpful and collaborative.
- Links are optional; never required to understand the message.

### 4.2 Profile: `user`
Tone: clear, friendly, minimal jargon.

```
Error: <what happened>.
Solution: <what to do>.
Ejemplo: <ejemplo correcto>.
More help: <optional URL>.
```

### 4.3 Profile: `dev`
Tone: precise, technical, contextual.

```
Error [CODE]: <mensaje>
Context: function=..., arg=..., value=...
Hint: ...
```

### 4.4 Profile: `qa`
Tone: systematic, reproducible.

```
[CODE] <mensaje> | function=... | input=...
Expected: yes/no
```

### 4.5 Profile: `agent`
Tone: structured, parsable.

```
code=... category=... action=... extra.foo=...
```

### 4.6 Profile: `debug`
Tone: deep diagnostics.

```
Error [CODE] (event_id=...):
Context chain: ...
Traceback (last N frames): ...
```

## 5. User-Facing Clarity Requirement

All exceptions and warnings intended for end users must:

1. Describe the problem in plain language.
2. Suggest a concrete fix or next step.
3. Avoid internal jargon unless the profile is `dev`/`debug`.

---

## Appendix A. Historical v0.1 Snapshot (Merged)

This appendix merges the previous content of `SPEC_SMONITOR_backup.md` so the
historical context remains in the main specification and no backup file is
needed.

### A.1 Historical identity and scope
- Historical version label: `v0.1 (Draft)`.
- Historical status label: `CONCEPT`.
- Historical project name variant: `monitor` (later consolidated to `smonitor`).

### A.2 Historical architecture snapshot

The v0.1 draft described the same core model:
- `core/` (`manager.py`, `decorator.py`, `context.py`)
- `emitters/` (`log.py`, `warn.py`, `error.py`)
- `handlers/` (`console.py`, `file.py`, `json.py`)
- `config/` (`discovery.py`)

The current spec preserves this architecture and extends it with:
- explicit config validation,
- CLI/report/bundle utilities,
- event schema validation,
- policy engine,
- profiling/timeline support,
- integration helpers and catalog-driven messaging.

### A.3 Historical feature priorities

The v0.1 draft prioritized:
1. orchestration across sibling libraries,
2. nested traceability (breadcrumbs),
3. standardized warning redirection,
4. session telemetry summary,
5. symmetry with the digest family.

These priorities remain valid and are implemented in the 0.10 hardening phase.

### A.4 Historical integration strategy

The v0.1 draft proposed phased adoption:
1. base library scaffold,
2. emitter injection in ecosystem libraries,
3. MolSysMT adoption for logging/warnings,
4. docs automation for monitored functions/signals.

Current status:
- phases 1 to 3 are implemented for current ecosystem integrations,
- docs/catalog tooling exists and can continue evolving as future work.

### A.5 Historical future ideas retained

The following ideas from v0.1 are still aligned with current roadmap:
- live status dashboard,
- AI-agent/LLM diagnostic interfaces,
- lightweight performance profiling augmentation.

They now map to the "Future Ideas" and Sentinel-related sections in this spec.
