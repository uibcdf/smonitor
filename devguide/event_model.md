# smonitor Developer Guide — Event Model

## Event Schema
Each emitted event is a dictionary with the following keys:

- `timestamp`: ISO 8601 string.
- `level`: one of `DEBUG`, `INFO`, `WARNING`, `ERROR`, `CRITICAL`.
- `source`: library/module (e.g., `molsysmt.select`).
- `message`: human-readable message.
- `context`: breadcrumb stack and metadata.
- `extra`: optional structured data.
Optional fields:
- `category`: logical category or warning class name.
- `code`: stable event code (e.g., `MSM-W010`).
- `library`: top-level library id (e.g., `molsysmt`).
- `exception_type`: exception class name.
- `event_id`: unique event identifier.
- `tags`: list of tags (e.g., `["io","selection"]`).

Example:
```json
{
  "timestamp": "2026-02-03T12:00:00Z",
  "level": "WARNING",
  "source": "molsysmt.select",
  "message": "Selection string is ambiguous",
  "context": {
    "chain": ["molsysmt.view", "arg_digest", "molsysmt.select"],
    "depth": 3
  },
  "extra": {
    "selection": "atom_name==CA"
  }
}
```

## Context Structure
The `context` section is produced by `core.context` and contains:
- `chain`: ordered list of frames
- `depth`: number of frames included
- `frames`: optional detailed frame data

Example frame:
```json
{
  "function": "select",
  "module": "molsysmt.basic",
  "args": {"selection": "atom_name==CA"},
  "time": "2026-02-03T12:00:00Z"
}
```

## Handler Contract
Handlers receive the full event dict and must:
- be side-effect safe
- avoid raising exceptions (errors should be swallowed or logged)
- accept `handle(event, *, profile="user")` or an equivalent signature.

Handler lists contain instances. A route's `send_to` list matches handler
names or class names.

## Severity Routing
Thresholds, coalescing, duplicate grouping and session severity counters
use the incoming event. Policy filters run before route transformations.
A route changing identity fields updates the fingerprint and human summary
of the delivered event. Explicitly dropped fields stay absent in the buffer.

[Operation receipts](../docs/content/user/library-integrators/scoped-capture.md#observe-one-operation)
see admitted catalog diagnostics before delivery callbacks. A policy filter
can suppress delivery while the report buffer and pytest bridge still see
the event. Handlers may apply further presentation rules.

## Retention and snapshots

Retention runs after delivery. A failed copy leaves the last good events
in place. The manager counts failures without recording the exception text
or retrying through the diagnostic system. Clearing the buffer invalidates
copies in flight. Resizing a nonempty buffer preserves its newest rows.

Read-only projections can borrow a window of references internally. Read
the pre-limit count and selected rows under the same lock. Copy user
payloads outside that lock. Public reports detach their bounded incident
rows. Rich bundles apply [structured redactions](../docs/content/user/bundles-and-export.md#privacy-controls)
before copying selected payloads. Identity-only collection reads just the
allowed fields and applies an optional correlation selector before its limit.

## Backward Compatibility
- If context data is not available, `context` may be `None`.
- Handlers should not assume `extra` exists.
