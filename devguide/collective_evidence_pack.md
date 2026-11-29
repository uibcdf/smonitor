# Collective Evidence Pack

This document is the cross-repo handoff artifact for collective validation with:
- `../depdigest`
- `../argdigest`
- `../pyunitwizard`

## What this is

`collective_evidence_pack.md` is the canonical checkpoint record for SMonitor:
- local evidence already validated in this repository,
- required cross-library E2E evidence,
- pending items that cannot be closed locally.

## How to use this file

1. Before each RC/stabilization checkpoint:
- refresh local evidence and references.

2. During cross-repo synchronization:
- compare status notes across all four repositories.

3. At go/no-go decisions:
- use decision placeholders to record owner, date, blockers, and evidence links.

## How to update this file

1. Update metadata (`Date`, `baseline`, `head reference`).
2. Refresh local quality and compatibility evidence.
3. Keep only reproducible, in-repo references.
4. Do not mark collective closure from local-only evidence.

## 2026-11-28 checkpoint

The recorded public baseline is SMonitor 0.23.0. The tested internal source
is [`d59a4f1`](https://git.uibcdf.org/MolI/smonitor/commit/d59a4f1a9c38efb37fb15a0265c97a703b880e30).
The [developer guide](README.md#development-checkpoint-2026-11-28) indexes the
work integrated in this source.

## 1. Local quality baseline (SMonitor)

The local run used `MolI_dev@3.14`, Python 3.14.10, Rich 15.0.0,
Ruff 0.16.5 and the published Pytest Receptor 1.2.2 from the Conda cache.
The result was 328 selected tests passed, including the collective error path.
The generator and its `--check` mode passed. Conda parsed the manifest's
`rich >=15` as a lower bound.

```bash
ruff check .
ruff format --check .
python -B devtools/devguide_index.py --check
SMONITOR_REQUIRE_COLLECTIVE_E2E=1 python -B -m pytest --receptor=llm \
  -o 'receptor_rerun_command=python -m pytest' \
  tests/test_devguide_reports.py tests/test_api_contract.py \
  tests/test_integrations_api_contract.py tests/test_capture_policy.py \
  tests/test_bundle.py tests/test_bundle_extended.py \
  tests/test_declaration_only_bundle.py tests/test_identity_bundle.py \
  tests/test_cli_config_strict.py tests/test_cli_extended.py \
  tests/test_config_surface_agreement.py tests/e2e/test_collective_error_path.py
```

The sibling packages were taken from committed source snapshots.

| Sibling | Source revision |
| --- | --- |
| PyUnitWizard | `d9f7b23e834a8aa07a8443502126753ee3882c1f` |
| ArgDigest | `cd277cd44ae9a6913dcb2e9c596702b70afed17d` |
| DepDigest | `60179c1f94c81045902557d1ca9599d4827160b8` |

The complete suite and hosted CI are pending. The full Ixtlilton run uses
the exact candidate when a turn becomes available. [MolI #69](https://git.uibcdf.org/MolI/MolI/issues/69)

## 2. Contract evidence index (SMonitor)

Use this section to keep concrete, local references for:
- shared collective error-path E2E module: `tests/e2e/test_collective_error_path.py`,
- event schema stability,
- profile behavior (`user`, `dev`, `qa`, `agent`),
- traceability tags and category semantics,
- bundle export contract and reproducibility path,
- integration behavior with sibling libraries.

## 3. Collective E2E target scenario (must be validated across repos)

Goal:
- an error raised in PyUnitWizard unit/conversion paths is surfaced as:
  1. ArgDigest contract error with caller context,
  2. SMonitor event/log with stable code and profile-consistent output,
  3. DepDigest remediation hint when dependency-related.

Minimum acceptance evidence:
- reproducible command/workflow,
- captured output/events or artifact,
- per-library references to tests/commits proving the path.

### Pytest Receptor pilot

The tracked test passed with `--receptor-events` and produced an
integrity-valid artifact with zero SMonitor extension records. Its
fresh-import fixture removes SMonitor after the pytest plugin has attached
its observer.

A temporary copy of the same test kept SMonitor loaded while refreshing
the three sibling imports. It passed with one extension record for
`ARG-ERR-VAL-001`. The corrected call succeeded and the artifact passed
`smonitor pytest-check --require-diagnostics`, using the package directories
that contain each provider's `_smonitor.py` as the provider roots.
The permanent bridge check is listed in the [next development steps](implementation_plan.md#next-development-steps).

## 4. Shared status template

```md
Status note (YYYY-MM-DD):
- smonitor: <done locally|in progress|blocked|pending> (<reference>)
- depdigest: <done locally|in progress|blocked|pending> (<reference>)
- argdigest: <done locally|in progress|blocked|pending> (<reference>)
- pyunitwizard: <done locally|in progress|blocked|pending> (<reference>)
- collective validation: <pending|in progress|done> (<evidence>)
```

## 5. Historical status note (2026-03-04)

The earlier checkpoint used SMonitor 0.11.4 at `cabb2d0`.

- smonitor: in progress (`devguide/implementation_plan.md` 1.0 stabilization section)
- depdigest: pending
- argdigest: in progress (consumer side profile parity pending collective evidence)
- pyunitwizard: done locally (`pyunitwizard@0.21.0` tag at `49494d5`, RC-close checklist complete)
- collective validation: in progress (PyUnitWizard RC closure synced; collective finality still pending)

## 6. Pending collective closures (from SMonitor perspective)

- cover the collective error and correction flow with the Receptor bridge attached,
- finalize cross-library traceability label contract by failure class,
- lock collective evidence for profile parity across all sibling libraries,
- confirm host-level health validation path across all four layers.

## 7. Decision log placeholders

- `go/no-go owner`:
- `date`:
- `collective evidence links`:
- `open blockers`:
- `resolution plan`:
