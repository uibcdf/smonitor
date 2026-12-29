# Audit CLI

The SMonitor CLI helps you validate configuration and generate reproducible diagnostics artifacts.

## Core commands

Validate project config:

```bash
smonitor --validate-config --config-path /path/to/package
```

Run a check event quickly:

```bash
smonitor --check --check-level WARNING --check-source mylib.api
```

Run a structured check event:

```bash
smonitor --check --check-event '{"level":"WARNING","message":"x","source":"mylib.api","code":"MYLIB-W001"}'
```

Export local bundle:

```bash
smonitor export --out smonitor_bundle --max-events 500
```

Compare two bundle snapshots:

```bash
smonitor compare current_bundle.json previous_bundle.json --format markdown
```

Render a saved rich bundle as an offline HTML report.

```bash
smonitor render bundle.json --out report.html
smonitor render current.json --previous previous.json --out sentinel.html
smonitor history reports --reference 2026-11-26 --out sentinel-history
smonitor history reports --reference 2026-11-26 --serve
```

See [offline HTML reports](bundles-and-export.md#offline-html-reports) for reports
that include a separate event file.

## Find bottlenecks in selected calls

If you only know the package, [discover candidate functions](../developer/observation.md#discover-functions-by-package)
in Python and use the selection for a focused observation. The CLI reads
the focused report. Keep the discovery page for reviewing the selection.

Use [selected-call observations](../developer/observation.md#find-repeated-work-in-sentinel)
saved after the scope closes. The example there creates the following two inputs.

```bash
smonitor bottlenecks after.json --limit 5
smonitor bottlenecks after.json --previous before.json --metric calls --out calls.html
smonitor bottlenecks after.json --previous before.json --metric wall --out elapsed.html
smonitor bottlenecks after.json --previous before.json --metric cpu --out cpu.html
```

The command writes `smonitor.bottlenecks@1` JSON to stdout. Optional `--out`
writes a new offline Sentinel page. Without `--metric`, Sentinel uses the
first available metric in the order `wall`, `cpu`, `calls`. CPU time measures
the observed thread. All clocks include monitoring overhead. Concurrent
durations can overlap.

Choose [the capture mode](../developer/observation.md#choose-what-to-measure)
in Python to reduce the cost of monitoring. The CLI can only rank recorded
data. For example, requesting `--metric wall` for a CPU-only observation
returns `insufficient_evidence` with reason `timings_unavailable` and empty
rankings. Omit `--metric` to see the CPU measurements or select
`--metric calls` to inspect frequency in any mode.

For a single observation, start with the largest totals. In a comparison,
start with the largest increases. `--limit` selects 1–64 rows per table
after ranking, with a default of 10. The JSON counts omitted rows.

| Ranking | How to read it |
| --- | --- |
| `functions` | Self time excludes selected children on the same thread. Unobserved work remains charged to the enclosing function. |
| `dependencies` | Inclusive time groups calls by nearest selected parent and target. Nested rows overlap. Enable `track_dependencies=True` when capturing. |

For example, 10 calls averaging 6 ms cost 60 ms. If 30 calls now average
7 ms, the increase is 150 ms. At the previous mean, 20 extra calls account
for 120 ms. The extra 1 ms across the 30 current calls accounts for 30 ms.
Inspect the caller for duplicated work first. Confirm the effect by rerunning
the same workload after any change.

The JSON uses nanoseconds. In each timed `change`, `volume_effect_ns`
prices the change in call count at the previous mean and rounds it to
nanoseconds. `cost_effect_ns` is the remainder of `delta_ns`. Both effects
are null if one side has zero calls. The `calls` metric reports only
`delta_calls`. These effects describe the measurement. They cannot establish
why a call became slower.

Both observations must use the same explicit workload ID, target labels
and kinds, identity mode, thread scope, timing mode and dependency setting.
`insufficient_evidence` gives the reason for a missing ranking, including
incomplete scopes. `no_calls` means no selected calls occurred. Processed
results return exit status 0. Invalid inputs return 2 with a catalog
diagnostic. For P95 summaries in ordinary bundles, use the command below.

## Compare saved profiling timings

Use `--profiling` to select the JSON comparison of two rich bundles,
Sentinel snapshots or received `bundle.json` files.

```bash
smonitor compare current.json previous.json --profiling
```

The `smonitor.profiling-comparison@1` result has `status` and `entries`.
Each entry gives the function or span `name`, `previous` and `current`
measurements (`p95_ms`, `sample_count`, `count`), and `delta_ms` for a pair of
P95 values. Unavailable values are `null`. Entries follow the initial sort
of the Sentinel profiling table, by current P95. [Sentinel comparison](bundles-and-export.md#compare-saved-runs-in-sentinel)

| Result or entry state | Meaning |
| --- | --- |
| `available` | At least one saved span has a usable P95. |
| `no_timings` | Neither input has usable P95 timings. |
| `redacted` | Source redaction in either input hides the profiling entries. |
| `unpaired_p95` | One of the two P95 values is unavailable. |
| `sample_counts_unavailable` | The pair has missing or inconsistent sample counts. |
| `limited_samples` | At least one P95 uses fewer than 20 samples. |
| `sample_counts_reported` | Both P95 values have at least 20 reported samples. |
| `profiling_series_limited` | A capture omitted timing records and the requested series could not be verified as complete. |

Interpret the deltas for matching workloads. The 20-sample marker describes
the nominal upper tail of a P95 sample. A successful command reports the
saved evidence, including unavailable or redacted comparisons.

## Check saved timings against a policy

Use `--profiling-policy` to check saved P95 timings against tolerances for
one workload. The second bundle is the reference.

```bash
smonitor compare current.json reference.json --profiling-policy policy.json
```

For example, `policy.json` can allow a P95 increase of up to 10 ms for
`trajectory.rmsd` when each run has at least 20 samples for that span.

```json
{
  "schema": "smonitor.profiling-policy@1",
  "workload_id": "pentalanine-512-v1",
  "checks": [
    {"name": "trajectory.rmsd", "max_p95_increase_ms": 10, "min_samples": 20}
  ]
}
```

Set the workload ID in a profiling hook before exporting each rich capture.
Use the same case-sensitive ID in both captures and the policy. Assign it to
matching inputs, settings and execution conditions. IDs start with a letter
or number and contain up to 128 ASCII letters, numbers, periods, underscores
or hyphens.

```python
import smonitor

smonitor.configure(profiling_hooks=[lambda: {"workload_id": "pentalanine-512-v1"}])
```

The CLI emits `smonitor.profiling-policy-result@1` with a status and the
result of each check. Each check gives the P95 difference when available and
the recorded sample counts. The increase limit must be finite and
nonnegative. Both sample counts must meet the positive integer minimum.

| Exit code | Status | Meaning |
| --- | --- | --- |
| `0` | `within_tolerance` | Every check meets the agreed limit. |
| `1` | `outside_tolerance` | At least one check exceeds its limit, even if another check lacks evidence. |
| `2` | | A bundle or policy is invalid or unreadable. The CLI reports a diagnostic on stderr. |
| `3` | `insufficient_evidence` | The workload could not be matched or a check lacks usable P95 values or enough samples. |

Use `--redact profiling_meta.workload_id` when exporting a bundle to hide the
ID. Shared Sentinel snapshots omit profiling metadata and remain usable
with `--profiling`. Missing, mismatched or redacted workload IDs produce exit
`3` without evaluating individual checks. Source redaction also prevents
evaluation.

When a capture reaches its profiling series limit, comparisons report
`omitted_timing_records` when available. A missing or later-admitted series
affected by this limit yields `profiling_series_limited` and insufficient
evidence. A continuously retained series can still satisfy its own check.
See [profiling series limits](profiling-in-your-library.md#limit-distinct-timing-series).

Use the same policy in [the Sentinel comparison and saved-run history](bundles-and-export.md#compare-saved-runs-in-sentinel)
with `render --previous` or `history --reference`.

## Query diagnostic guidance as JSON

Use the same [local rules as Sentinel](bundles-and-export.md#add-diagnostic-guidance-to-a-report)
to find applicable actions for a rich bundle.

```bash
smonitor guidance failed.json --rules contacts-guidance.json
smonitor guidance capture/bundle.json --events capture/events.jsonl --rules contacts-guidance.json
```

The result uses schema `smonitor.bundle-guidance@1`. `matches` contains the
matching rules once each, in file order, with `documentation` set to `null`
when the rule supplies only an action. The result contains selected rule text
and numeric evidence coverage. It leaves raw messages, values, and paths in
the original capture.

Pass `--correlation-id attempt-42` to select rows and incident samples whose
top-level correlation ID is still visible after redaction and exactly
matches `attempt-42`. Scoped results describe that selection with
`coverage.scope` set to `correlation_id`. They omit the supplied ID.

Long-lived development tools can evaluate the same rules in their process.

```python
from smonitor.guidance import evaluate_bundle_guidance

result = evaluate_bundle_guidance(
    "failed.json", "contacts-guidance.json", correlation_id="attempt-42"
)
```

`coverage` counts the selected exported event rows, retained incident
samples, and rows or samples with a visible code, source, and argument after
redaction. An event present in both places can contribute twice to coverage.
An empty `matches` list means the available evidence matched no rule. Check
the workflow outcome independently. The application owns the decision to
rerun and supplies any scientific parameter.

Exit status `0` means the command processed the evidence, including a
result with no matches. Unreadable rules or invalid inputs return `2`
with a catalog diagnostic on stderr. Use a rich bundle for this command.

### Compare a failure and a retry

Give each attempt its own opaque correlation ID when recording diagnostics.
If both attempts are in one capture, select them from that file. For example,
after checking that the corrected contact map equals a known reference, run

```bash
smonitor guidance session.json --rules contacts-guidance.json \
  --previous-correlation-id attempt-42 --correlation-id attempt-43 \
  --retry-check passed --out retry.html
```

For separate captures, use the retry as the positional input. Supply each
JSONL file explicitly if its rows are needed.

```bash
smonitor guidance retry/bundle.json --events retry/events.jsonl \
  --previous failed/bundle.json --previous-events failed/events.jsonl \
  --rules contacts-guidance.json --previous-correlation-id attempt-42 \
  --correlation-id attempt-43 --allow-cause-code MYLIB-UNIT-001
```

The command writes `smonitor.attempt-guidance@1` JSON to stdout. Optional
`--out` creates a new offline page from the same result. Only the rules
observed in the selected attempts appear, once per rule in file order.
`observed` is `previous_only`, `both`, or `current_only`. Each rule has
separate lists of reported cause codes for `previous` and `current`.
Both lists default to empty. Repeat `--allow-cause-code` for each approved
exact `extra.cause_code` value. Use rules and approved codes suitable for
the intended audience. Free text and exception chains stay in the capture.

Inspect `coverage.previous.status` and `coverage.current.status` alongside
the counts. Both inputs honor the combined omissions before selection.

| Status | Meaning |
| --- | --- |
| `matched` | At least one local rule matched. |
| `redacted` | A capture policy hides a required field. |
| `no_evidence` | No row or incident sample was selected. Check the IDs and retained window. |
| `no_visible_selectors` | The selection lacks a complete code, source and argument. |
| `no_match` | At least one complete selector was visible and none matched a local rule. |

Supply `--retry-check passed` or `--retry-check failed` only after a
separate check of the actual result. Omitting it yields `not_provided`,
even if the retry has no recorded diagnostics. Exit status reports whether
SMonitor processed the comparison. The command never runs the operation.

## Configuration scope

Use `--config-path` to select a project when running `--validate-config`,
`--check`, `--report`, or `export` from another directory. SMonitor reads the
selected configuration once per invocation and includes it in `project_config`
when exporting. Environment variables and explicit CLI options still override
project settings in the effective configuration.

## When to use CLI in your workflow

Use CLI checks in:
- pre-commit validation of docs/config changes,
- CI smoke tests,
- release gate verification,
- support triage sessions.

## Suggested CI smoke block

```bash
pytest -q
smonitor --check --config-path .
smonitor export --out /tmp/smonitor_bundle --no-events --force
```

## Notes

- `--check` is useful for fast sanity checks.
- `export` is local-first; users decide if they share bundles.
- `compare` is useful in CI/support handoff to answer what changed between two runs.
- for sensitive environments, use redact options during export.
