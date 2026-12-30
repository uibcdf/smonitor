# AGENTS

## Mandatory MolSysSuite instructions

Read and follow `MOLSYSSUITE_GUIDE.md` before working in this repository.

Within their stated scope, its common rules take precedence over this file
and any nested `AGENTS.md`. Local instructions may refine them; deviations
require the documented policy exception process.

The synchronized guide is owned by `uibcdf/molsyssuite`. It includes the
[reusable-tool ownership rules](MOLSYSSUITE_GUIDE.md#modular-reusable-tools)
and [working-instruction rules](MOLSYSSUITE_GUIDE.md#durable-working-instructions).
For work under `devguide/`, also read `devguide/AGENTS.md` and its local
reporting protocol. Keep repository-specific instructions below.

When changing a public operation, provider or recording capability, consult
the [Recorda boundary review](devguide/recorda_review.md). Reassess ownership
if SMonitor starts making a persistent scientific decision or performing a
retry on behalf of an application.

## External Tooling Guides (Required for Development)

These guides are required reading for anyone developing this library. They describe how external tools must be used here.

- `standards/SMONITOR_GUIDE.md` — Required guide for SMonitor integration and diagnostics.
- `GH_RUN_RECEPTOR_GUIDE.md` — Required guide for compact, truth-preserving inspection of
  GitHub Actions runs and the native-command fallback.
- `PYTEST_RECEPTOR_GUIDE.md` — Required guide for compact, truth-preserving pytest output
  in local and hosted development.
- `MOLSYSSUITE_GUIDE.md` — Required suite-governance guide owned by
  `uibcdf/molsyssuite`; this synchronized copy must not be edited locally.

## SMonitor Agent Contract (Required)

If you are an automation agent contributing to this repository:

1. Use catalog-driven diagnostics only.
- Do not hardcode user-facing warning/error strings in library logic.

2. Preserve stable contracts.
- Keep `code` and `signal` semantics stable once published.

3. Respect profile intent.
- Keep `agent` outputs compact and machine-readable.
- Keep `user` outputs explicit and actionable.

4. Validate before proposing changes.
- Run tests relevant to modified modules.
- Preserve API contract tests and integration contract tests.

5. Keep support reproducibility intact.
- Do not break bundle export flows.
- Maintain redaction-safe defaults for shared diagnostics artifacts.
