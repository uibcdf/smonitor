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

### Permanent Pytest Receptor check

The [collective test module](../tests/e2e/test_collective_error_path.py) runs the
same scenario with fresh imports and in a dedicated pytest subprocess that keeps
SMonitor's installed observer attached. The subprocess verifies that the
corrected quantity is accepted without another `ARG-ERR-VAL-001` diagnostic.

The current test also captures an operation receipt for each attempt.
It explicitly approves the emission source `argdigest.core.registry.run`,
checks that the failing receipt agrees with the JSON stream without
retaining the support marker, then requires an empty, complete receipt
for the corrected quantity. These assertions apply from the scoped
observer change onward.
The parent requires a passing pytest outcome and a complete artifact that passes
SMonitor's diagnostic policy with `require_diagnostics=True`. It checks that
the code appears in the test's call phase with the invalid quantity's
correlation ID.

```bash
SMONITOR_REQUIRE_COLLECTIVE_E2E=1 python -B -m pytest --receptor=llm \
  -o 'receptor_rerun_command=python -m pytest' \
  tests/e2e/test_collective_error_path.py tests/test_pytest_bridge.py \
  tests/test_support_library_bootstrap.py
```

Nine tests passed locally in `MolI_dev@3.14` with Python 3.14.10 and the
published Pytest Receptor 1.2.2. The clean sibling snapshots were ArgDigest
`6ab0b8ba63398a4451411b37a0a17af6a3190561`, DepDigest
`60179c1f94c81045902557d1ca9599d4827160b8`, and PyUnitWizard
`3be57cecd12592884bca88b6ce54d5e1cbbaa744`. A control in a disposable copy
reloaded SMonitor in the subprocess and failed the gate with
`diagnostics_missing`.

### Diagnosis and recovery in user and agent profiles

The [collective test module](../tests/e2e/test_collective_error_path.py)
exercises a length constraint whose input is a time quantity, and a
workflow that gates its Pint conversion through DepDigest. Each case runs
under both profiles. The user sees the failing argument and the required
dimension, or the commands for installing the backend. The agent receives
a JSON record with the code, caller, correlation ID and the diagnostic
context. The code, source and fingerprint agree across both profiles.

The corrected length satisfies the argument contract. For the dependency
case, the test temporarily hides Pint from DepDigest's discovery during the
failed attempt. Restoring discovery lets PyUnitWizard convert 1 nm to
10 Å without another `DEP-ERR-MISS-001`. The environment and installed
packages are reused throughout.

```bash
SMONITOR_REQUIRE_COLLECTIVE_E2E=1 python -B -m pytest --receptor=llm \
  -o 'receptor_rerun_command=python -m pytest' tests/e2e/test_collective_error_path.py
```

In a separate probe of PyUnitWizard `e26492d`, direct
`configure.load_library("openmm.unit")` raised `ModuleNotFoundError`
while the backend was hidden from dependency discovery. The SMonitor
buffer had no new event. Restoring discovery let the backend load. The
direct loading path in PyUnitWizard owns the missing diagnostic.

### OpenMM recovery in the local Sentinel history

The [recovery pilot](../benchmarks/sentinel_openmm_recovery.py) exercises the
direct loader with OpenMM installed. It temporarily hides only `openmm.unit`
from DepDigest's discovery. The failure and retry captures run in fresh
processes so each has its own counters. In the retry process the pilot
restores discovery before capturing the successful attempt. Profiling is off
and each bundle exports at most eight event rows.

Run from the SMonitor checkout in `MolI_dev@3.14`. Point
`pyunitwizard_source` to the checkout containing PyUnitWizard commit
`2dacb7b` and `workspace` to the sibling ArgDigest and DepDigest checkouts.

```bash
PYTHONPATH="$PWD:$pyunitwizard_source:$workspace/argdigest:$workspace/depdigest" \
  python -B benchmarks/sentinel_openmm_recovery.py "$destination"
```

Choose a new directory for `destination`. Open `sentinel/index.html` and
use the failed run as the reference. The pilot checks the rich bundles and
the rendered pages.

| Capture | Evidence |
| --- | --- |
| `failed` | One `DEP-ERR-MISS-001` from `pyunitwizard.configure.load_library`. The report shows the OpenMM installation commands. |
| `recovered` | The comparison marks the incident as previous only. OpenMM converts 1 nm to 10 Å and the result is saved in `runs/recovered/conversion.json`. |
| `incomplete` | The failure summary retains the incident count and has zero exported event rows. The summary cannot verify a retry or a conversion. |

`verification.json` records the diagnostic delta, the verified value,
what the incomplete capture lacks, and the matching Sentinel pages. With
PyUnitWizard `e26492d`, the pilot fails at the required diagnostic check.
Local verification used OpenMM 8.6.1, ArgDigest `81f1c55` and DepDigest
`5ef6b22`.
[PyUnitWizard PR #92](https://git.uibcdf.org/MolI/pyunitwizard/pulls/92)
contains the tested fix.

### Cross-library diagnostic baseline

The collective test now builds an identity baseline with
`smonitor pytest-baseline` from a passing reference run. That run records the
expected `ARG-ERR-VAL-001` for the invalid length and verifies the corrected
call. Each check runs `smonitor pytest-check` against the same baseline and
the declared provider catalogs.

| Evidence | Pytest result | Diagnostic policy |
| --- | --- | --- |
| An independent repeat of the reference | PASS | Exit 0 with the same expected identity. The event retains its test phase and correlation ID. |
| The same workflow with a second ArgDigest validation error | PASS | Exit 1 with `new_diagnostic_identity` for `ARG-ERR-TYPE-001`. |
| The second error arrives after the 65,536-byte artifact cap | PASS | Exit 1 with `artifact_truncated`, `extensions_incomplete`, and `extensions_dropped`. The finalized artifact preserves the outcome of 162 passing cases. |

The capped run retains the known reference event and drops the new one. A
policy check must still reject that capture even though the retained identity
set agrees with the reference. The extra passing cases exist to reach the cap;
the diagnostic identities come from the libraries' validation paths.

```bash
SMONITOR_REQUIRE_COLLECTIVE_E2E=1 python -B -m pytest --receptor=llm \
  -o 'receptor_rerun_command=python -m pytest' \
  tests/e2e/test_collective_error_path.py tests/test_pytest_policy.py \
  tests/test_pytest_bridge.py tests/test_support_library_bootstrap.py
```

### Collective diagnostic and profiling pilot

[Run the pilot](../benchmarks/sentinel_collective.py) with the editable
`MolI_dev@3.14` installation and a new output directory.

```bash
export OPENBLAS_NUM_THREADS=1 OMP_NUM_THREADS=1 MKL_NUM_THREADS=1
export RAYON_NUM_THREADS=1 NUMEXPR_NUM_THREADS=1
python -B benchmarks/sentinel_collective.py "$runs"
```

Each case runs in a fresh Pytest Receptor session. ArgDigest validates a
distance and PyUnitWizard converts it to Ångströms. The known invalid
quantity supplies the reference diagnostic. Separate JSON files preserve the
scientific value, diagnostic policy result, and profiling policy result.
The repeat, diagnostic and slowdown cases record 24 samples each. The
profiling policy allows a 10 ms increase with at least 20 samples per run.

| Control | Pytest | Diagnostic policy | Profiling policy |
| --- | --- | --- | --- |
| Independent repeat | PASS | Within baseline | Within tolerance |
| Added ArgDigest type diagnostic | PASS | New `ARG-ERR-TYPE-001` identity | Within tolerance |
| Controlled delay inside the conversion span | PASS | Within baseline | Outside tolerance |
| Capture with two samples | PASS | Within baseline | Insufficient evidence |

The reference and all four controls recorded the same scientific value
for `1 nm` expressed in Ångströms. The slowdown increased P95 by 20.44 ms
relative to the reference, and the independent repeat changed by −0.03 ms.
The pilot used ArgDigest `81f1c55`, DepDigest `5ef6b22`, and PyUnitWizard
`e26492d` in `MolI_dev@3.14`.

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

- finalize cross-library traceability label contract by failure class,
- lock collective evidence for profile parity across all sibling libraries,
- confirm host-level health validation path across all four layers.

## 7. Decision log placeholders

- `go/no-go owner`:
- `date`:
- `collective evidence links`:
- `open blockers`:
- `resolution plan`:
