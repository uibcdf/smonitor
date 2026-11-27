# Bundles and Export

Local bundles capture current SMonitor state and recent events for troubleshooting.

## Export examples

```bash
smonitor export --out smonitor_bundle --max-events 500
smonitor export --out smonitor_bundle --since 2026-02-06T00:00:00
smonitor export --out smonitor_bundle --drop-extra --redact extra.password
smonitor compare current_bundle.json previous_bundle.json --format markdown
```

Generated artifacts:
- `bundle.json` (config, policy, codes/signals, report)
- `events.jsonl` (optional recent events)

Use `--out bundle.json` for a single-file export.

Bundle comparisons focus on triage changes between runs:
- new/disappeared/recurrent incident fingerprints,
- code-count deltas,
- slow-signal deltas.

## Privacy controls

- `--drop-extra` removes the event's `extra` payload. It also omits values
  derived from that payload in action fields, resource rankings, coalesced
  warnings, and recent slow signals.
- `--drop-context` removes the event's `context` payload, including captured
  call frames.
- `--redact` replaces a dotted dictionary field such as `extra.session.user`
  with `***`. It also covers copies in human and incident summaries and
  corresponding fields in coalesced, duplicate, and slow-signal summaries.

These controls apply to incidents in `report` and `triage` even with
`--no-events`. Redacting `extra.resource` also removes resource labels from
counts and rankings.

## Redaction policy examples

Minimal redaction (keep context, hide credentials):

```bash
smonitor export --out smonitor_bundle --redact extra.password --redact extra.token
```

Omit call frames and redact selected paths and usernames in `extra`.

```bash
smonitor export \
  --out smonitor_bundle \
  --drop-context \
  --redact extra.session.user \
  --redact extra.local_path
```

Omit both structured event payloads.

```bash
smonitor export --out smonitor_bundle --drop-extra --drop-context
```

Review rich bundles before sharing. Rendered messages, source names, command
arguments, and project configuration can still contain local details. Use a
fresh output path to keep previously exported rows out of a new bundle. For
example, `--append-events` retains the previous rows in `events.jsonl`.

## Buffer requirement

Event exports require buffering:

```python
SMONITOR = {"event_buffer_size": 500}
```

Once the buffer is full, each new event replaces the oldest. Lowering
`event_buffer_size` immediately discards the oldest retained events. Setting
it to `0` clears the history, including any event copies in progress at the
time. Raising it later starts with an empty buffer. Bundle event summaries
and rows share one snapshot of retained events. The time and count filters
select rows from that snapshot.

## Narrow identity bundle for strict consumers

`collect_identity_bundle()` and `export_identity_bundle()` are opt-in,
nonemitting options for sharing bounded event identities.

```python
bundle = smonitor.collect_identity_bundle(
    max_events=20, allowed_codes={"MYLIB-W001"}
)
smonitor.export_identity_bundle(
    "support-identities.json", max_events=20, allowed_codes={"MYLIB-W001"}
)
```

This single-file JSON profile exports a schema, timestamp, fixed producer name,
coverage counts, a list of omitted sections, and at most 100 retained events.
Each event contains only a validated level, a 16-character fingerprint, and a
code if the application explicitly approved that exact code in `allowed_codes`.
The allowlist accepts up to 128 uppercase code identifiers; its strings remain
the application's responsibility. The profile excludes `argv`, paths, runtime
identifiers, configuration, catalogs, messages, source, context, extra, report,
and project configuration. It never flushes pending coalesced or duplicate
summaries or invokes handlers. It does not claim complete history: the buffer,
earlier filtering and pending summaries can omit observations. Fingerprints
support correlation and should not be treated as a secrecy guarantee.

The default `collect_bundle()` and `export_bundle()` remain the rich support
artifacts and keep their existing export behavior and redaction options.

### Select one attempt from a shared buffer

Pass the attempt's `correlation_id` to `collect_identity_bundle()` or
`export_identity_bundle()` to select its retained events.

```python
smonitor.export_identity_bundle(
    "attempt-identities.json", correlation_id="attempt-42",
    allowed_codes={"MYLIB-W001"}
)
```

Selection uses an exact string match before applying `max_events`. The
correlation ID serves as a local selector. Coverage counts describe matching
retained events and carry the fixed marker `"scope": "correlation_id"`.
The comparison output identifies scoped captures and reports their actual
coverage, including empty selections. Other attempts remain available in the
same buffer.

### Compare two identity captures

Pass the current and previous `smonitor.identity-bundle@1` files to the
existing comparison command.

```bash
smonitor compare after-identities.json before-identities.json --format markdown
```

The JSON result uses `smonitor.identity-bundle-comparison@1`. It reports code
and fingerprint counts for each capture, their deltas, and each capture's
coverage. Coverage includes retained and selected event totals, the selection
limit, omitted code and fingerprint counts, and the known limits on history.
Both output formats limit their contents to validated identities and coverage.

Compare captures made with the same selection and code approval settings where
possible. A count of zero describes the selected observations. Filtering,
retention, pending summaries, and code approval affect what reaches an export.
Use the native attempt result as evidence of recovery.

## You are done when

- `smonitor export` generates the expected files,
- `smonitor compare` shows meaningful diffs across representative runs,
- sensitive fields are removed/redacted according to policy,
- your support workflow can reproduce issues from the exported bundle.
