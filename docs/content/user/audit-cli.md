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
