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

## Offline HTML reports

Render an existing single-file rich bundle and open the HTML file in a regular browser.

```bash
smonitor render bundle.json --out report.html
```

For a directory export, pass the event file from the same export to include the timeline.

```bash
smonitor render smonitor_bundle/bundle.json --events smonitor_bundle/events.jsonl --out report.html
```

Omit `--events` to render a directory export's summary by itself. Use a fresh directory
when exporting rows for a report. An appended `events.jsonl` can include rows from earlier
exports, while the retained counts describe the snapshot in `bundle.json`.

The report shows warnings, errors, retained events, and the number of exported rows
separately. Incident groups use the available coded fingerprints and hints. Exported
event rows are ordered by timestamp, with undated rows at the end. Bundles exported
with a row limit or without rows still show their available incident summaries.

`render` creates a standalone file and requires a new output path. It uses the values
and redaction settings in the bundle. Review the resulting HTML before sharing it.

### Compare saved runs in Sentinel

Supply the current and previous rich bundles to open their local comparison in a browser.

```bash
smonitor render current.json --previous previous.json --out sentinel.html
```

Search by code, source, or fingerprint and filter for new, recurrent, or
previous-only incident groups. The comparison uses retained fingerprint counts
and shows groups with a diagnostic code available in either bundle. Each run
also has its own incident summary and exported event rows. For directory
exports, select their separate rows with `--events` and `--previous-events`.

**Comparison evidence** shows the retained event total, the event rows shown,
and the available counts for each run. A limited or summary-only export can
still supply retained fingerprint counts for the comparison. The table marks
redacted and unavailable counts explicitly. Shared snapshots list selected
code counts and have no event rows.

The profiling table initially ranks functions and spans by current P95 per
call in milliseconds. In **Order by**, choose **Largest P95 increase** to
bring the largest increases from the reference to the top. Timings that lack
either P95 appear after the paired timings in that order. The table shows
the samples used out of recorded calls where available. **Sample evidence**
marks missing P95 pairs and unavailable sample counts. It flags pairs with
fewer than 20 samples on either side because their nominal upper 5% contains
less than one sample. Compare matching workloads when interpreting timing changes.

Pass a local [profiling policy](audit-cli.md#check-saved-timings-against-a-policy)
to see its result in the comparison.

```bash
smonitor render current.json --previous previous.json --out sentinel.html \
    --profiling-policy policy.json
```

The policy table shows the previous and current P95, increase limit and
sample requirements for each check. The HTML command returns success when
it writes the report. Use `smonitor compare --profiling-policy` to use the
policy result as a shell exit status.

Both run views apply the combined redaction settings. Fingerprint redaction
suppresses the incident comparison, and source redaction hides named profiling
entries. The generated viewer opens directly from disk with its data and
filters available offline.

### Add diagnostic guidance to a report

Pass a local JSON rule file with `--guidance` when rendering a rich bundle or
comparing two runs. For example, save this list as `contacts-guidance.json`.

```json
[
  {
    "code": "MSM-ERR-ARG-001",
    "source": "molsysmt.structure.get_contacts.get_contacts",
    "argument": "threshold",
    "action": "Pass a finite, nonnegative scalar distance for threshold. Use the cutoff specified in your analysis protocol.",
    "documentation": "https://www.uibcdf.org/molsysmt/content/user/tools/structure/get_contacts.html"
  }
]
```

```bash
smonitor render corrected.json --previous failed.json \
  --guidance contacts-guidance.json --out sentinel.html
```

Use the exact `code`, `source`, and `extra.argument` recorded in the bundle.
Each unique combination can have one action and an optional HTTPS
documentation link. A run shows the action once when a row or a retained
incident sample contains all three fields after redaction. Comparisons
use the combined redactions and show the guidance under the matching run.
Shared snapshots carry aggregate counts and omit the fields needed to match
these rules. The action is readable offline and the documentation link
opens when selected.

### Review a corrected attempt

Use [attempt comparisons](audit-cli.md#compare-a-failure-and-a-retry)
when a long-running process retains earlier failures. Select two distinct
correlation IDs in a rich capture and add `--out retry.html` to the
`smonitor guidance` command. The page groups actions by where the evidence
appeared. Start with **Retry only** and **Both attempts**. **Previous only**
explains the earlier failure and can also reflect incomplete retry history.

For a distance cutoff, check the corrected output against the expected
contact map before supplying the result of that check. The report keeps
this observation separate from the available diagnostic rows and samples.
An event and its retained incident sample can describe the same failure.

### Index saved runs in Sentinel

Store each run in its own folder with a `bundle.json` file. For example, a
folder of exports can contain `reports/2026-11-26/bundle.json` and
`reports/2026-11-28/bundle.json`. Use the reference folder's name when
generating the index.

```bash
smonitor history reports --reference 2026-11-26 --out sentinel-history
```

Open `sentinel-history/index.html`. The index orders runs by export date and
lists warning and error totals, retained events, and profiling availability.
Each run links to its details and each non-reference run links to a comparison
with the selected reference. The relative links work when moving the result
directory as a whole.

Filter the history by all or part of a diagnostic code. Each matching run shows
its retained count, including when the export has no individual event rows.
The filter reports how many runs have unavailable counts and respects the
history's combined redactions.

Open **Profiling history** and choose a function or span to review its P95,
change from the reference, and sample count out of recorded calls. The panel
shows every saved run and marks unavailable values with a dash. Use matching
workloads when interpreting changes. Source redaction hides named profiling
entries across the history.

Use `--profiling-policy policy.json` with `--out` or `--serve` to show a
policy result for each run against the selected reference. Filter the list
with **Profiling policy result** and open **Compare with reference** for
the supporting timings and samples. A run with a missing or redacted
workload ID shows **Insufficient evidence**. The history's combined
redactions also apply to policy results.

Pass `--include-event-files` to use adjacent `events.jsonl` files for runs with
no embedded rows. Use it with event files from the same export as each
`bundle.json`. The history applies the combined redactions from all snapshots
to its reports and comparisons. A new output directory keeps earlier generated
histories available and leaves the source bundles in place.

Pass `--guidance contacts-guidance.json` to use the same
[local rules](#add-diagnostic-guidance-to-a-report) on the run details and
comparison pages. The index keeps its existing run counts and links. Guidance
from a separate event file requires `--include-event-files` when the rich
bundle itself has no matching incident sample.

### Watch saved runs locally

```bash
smonitor history reports --reference 2026-11-26 --serve
```

Open the URL printed by the command. The index checks for changes every five
seconds while visible and retains the code filter and selected profiling entry
when available. Run and comparison links keep pointing at the same folders as
new runs appear. Add a completed run by moving its export folder into `reports`
after writing the bundle and its optional event file.

Add `--guidance contacts-guidance.json` to enable guidance in the live run
details and comparisons. Sentinel reads the file at startup. Restart the
server to use an updated rule file. Index refreshes still use bundle and
event-file metadata.

Sentinel also reads an optional profiling policy at startup. Restart the
server after editing the policy. The selected result filter stays in place
when the index refreshes.

While the bundles stay the same, an index refresh only checks file metadata.
When a bundle changes, the live index reloads that file and reuses validated
summaries for the other runs. Run details and comparisons reuse the validated
redaction policies for unchanged bundles. They read the event rows of the
runs they show and apply the combined redactions from the whole history.
If the history changes during rendering, Sentinel retries the view once.

To update a run from an instrumented workflow,
export a complete `bundle.json` at each checkpoint.

```python
smonitor.export_bundle("reports/analysis/bundle.json", atomic=True, force=True,
                       include_events=False)
```

The CLI equivalent is `smonitor export --out reports/analysis/bundle.json --atomic --force`.
It exports evidence from the CLI process. Use the Python call inside the
instrumented process to export its evidence.

Atomic export writes a private file in the destination directory and publishes
it only after the write completes. Readers see the previous or next complete
file. `force=True` permits replacement. Creating the file without `force`
requires hard-link support and preserves any competing publisher's file.
Use a single-file bundle for this mode. Export at useful workflow checkpoints
and on completion.
For progress snapshots, `export_bundle(..., include_events=False)` keeps the
diagnostic and profiling summaries. The final export can include a bounded
set of event rows through `max_events`.

The command listens on `127.0.0.1`, uses a private URL for the session, and
renders reports from saved bundles. Keep that URL private. Pass a port after
`--serve` to choose it explicitly. Stop the server with Ctrl+C. The offline
`--out` mode remains available when you need files to open or transfer later.

When one existing run changes, the browser can replace just its card and
refresh the filters and profiling view. Sentinel keeps two recently served
index revisions for this update. The browser receives the full index when
its revision is unavailable, runs are added or removed, multiple runs or
the reference change, or the combined redactions change. Unchanged polls
return HTTP 304 with an empty body.

The live index lists the available functions and spans. Select one under
**Profiling history** to load its P95 values and sample counts for the
current revision. Sentinel refreshes the selection when a checkpoint changes
the index. Offline HTML includes the measurements for use from disk.

### Prepare a team snapshot

Review the smaller JSON snapshot from a rich local bundle before sharing it.

```bash
smonitor prepare-share run/bundle.json --out team-runs/run-01/bundle.json \
    --allow-code MSM-ERR-ARG-001 --allow-timing trajectory.fit --include-environment
smonitor history team-runs --reference run-01 --out team-history
```

The `smonitor.sentinel-snapshot@1` format contains the export time and
aggregate warning, error, and retained-event totals. Each `--allow-code` adds
the retained count for a selected code when the source provides counts. Each
`--allow-timing` selects P95 and the available sample and call counts. The
projection keeps timing summaries with complete series coverage and observes
source code and source-name redactions. Review which
diagnostic and timing identifiers are appropriate for the intended team.

`--include-environment` adds the recorded SMonitor base version with a
development marker when applicable, Python major/minor and implementation, and
platform system and architecture. The default snapshot contains totals and
time for review. Use `render --previous` or `history` to compare the selected
counts and timings. Their comparison shows missing counts separately from
observed zeros.

In a history with recorded runtime metadata, combine the version and
environment filters with the diagnostic code search. Development captures
have their own version label. Choose **Unrecorded** to find runs that omit
the selected metadata. The live index keeps these selections as runs arrive.

### Receive a snapshot into a local history

```bash
smonitor receive snapshot.json --into team-runs --run analysis-01 --revision 1
smonitor history team-runs --reference run-analysis-01 --serve
```

`receive` validates the compact exchange schema and accepts snapshots up to
64 KiB. Choose a stable lower-case run identifier using letters, digits,
hyphens, and underscores. The command saves the receipt in the `run-` folder
matching that identifier. Use a higher positive revision for the next
checkpoint, even when the captures have the same export time.

Retrying the current revision with identical data preserves the existing
receipt. Older revisions and conflicting data at the same revision are
rejected. The receiver serializes writes for each run and replaces its receipt
atomically. Use an operator-owned local receiving directory.

### Try team access on loopback

Create a private token file containing one random URL-safe token of 32–128
characters. Keep the token under the operator's filesystem permissions and
give it to the client allowed to submit snapshots.

```bash
smonitor history team-runs --reference run-analysis-01 --serve 8765 \
    --receive-token-file writer.key --visible-days 7
```

The printed URL grants read access to the local session. A client submits
the prepared JSON with `PUT /receive/<run>/<revision>`, `Content-Type:
application/json`, and an `Authorization: Bearer <token>` header. Successful
updates and identical retries return `204`. The team view reads validated
receipts in its receiving directory.

The optional window is measured from a receipt file's last accepted write.
An identical retry leaves its age intact. Expiry hides a run from the index
and its direct report or comparison links. If the reference expires, the
remaining runs can still be inspected. The window governs visibility through
this server. Manage on-disk retention separately in the receiving directory.

### Scope writers and plan cleanup

Use `--writers-file writers.json` in place of the single writer token to limit
writes by producer. The private JSON file maps lower-case producer identifiers
to distinct random URL-safe tokens. Use letters, digits, or underscores in the
producer identifiers. The upload path is `PUT /receive/<producer>--<run>/<revision>`.
Remove an entry by atomically replacing the registry file to revoke that token
for subsequent uploads. An empty object revokes all writers.

```bash
smonitor prune team-runs --older-than-days 7
smonitor prune team-runs --older-than-days 7 --apply
```

The first command reports eligible validated receipts and their sizes. The
second rechecks their age under the run lock and removes the eligible receipt
files. It keeps each retired revision number so a delayed retry cannot restore
that revision. The JSON result lists removed and skipped receipts.

### Submit a prepared snapshot from a workflow

```bash
smonitor send snapshot.json --port 8765 --token-file analysis.key \
    --run analysis--pentalanine --revision 1
```

`send` validates the compact snapshot before connecting to the local loopback
receiver. It reads the producer token from the private file and reports the
accepted run and revision as JSON. Use the same revision when retrying an
identical capture, and increment it at the next workflow checkpoint.

## Privacy controls

- `--drop-extra` removes the event's `extra` payload. It also omits values
  derived from that payload in action fields, resource rankings, coalesced
  warnings, and recent slow signals.
- `--drop-context` removes the event's `context` payload, including captured
  call frames.
- `--redact` replaces a dotted dictionary field such as `extra.session.user`
  with `***`. It also covers copies in human and incident summaries and
  corresponding fields in coalesced, duplicate, and slow-signal summaries.
  For slow signals, selecting `tags` or `extra.signal_tags` masks both copies
  in the event. Use `--drop-context` to omit separate frame metadata.

These controls apply to incidents in `report` and `triage` even with
`--no-events`. Redacting `source`, `category`, `code`, `fingerprint` or
`extra.resource` removes the associated count keys and rankings. The
retained event total stays visible. Redacting `code` masks the code in
fingerprint rankings and recurrent incidents. Redact `fingerprint` as well
to omit those groups entirely.

When either rich bundle hides codes or fingerprints, `compare_bundles`
lists that dimension in `redacted_fields` and leaves its deltas empty.
Treat those results as unavailable. Other dimensions remain comparable.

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

Review rich bundles before sharing. Redaction follows structured event
paths. The same text can still appear independently in rendered messages,
profiling data, catalogs, policies, command arguments or project configuration.
Use a fresh output path to keep previously exported rows out of a new
bundle. For example, `--append-events` retains previous rows in `events.jsonl`.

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

Some diagnostic values, such as thread locks, cannot be copied into the
buffer. A failed copy leaves previous rows intact and delivery continues.
The report includes `event_retention_failures` when the manager has seen
such failures. Sentinel displays this count in the rich report and history.
The count excludes ordinary evictions and events sent while buffering was
off. Use simple, copyable metadata when you need a retained event.

You can annotate the event rows returned by `manager.recent_events()`,
`smonitor.report()` and `smonitor.collect_bundle()` without changing
later reports. Custom values should support Python's deep-copy protocol.
If a stored value refuses a later copy, SMonitor masks that value with
`***` in the returned snapshot. Use `manager.recent_events(limit=10)`
to copy only the last ten rows.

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
