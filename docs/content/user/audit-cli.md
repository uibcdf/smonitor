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
