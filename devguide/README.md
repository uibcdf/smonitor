# smonitor Developer Guide

[Issue tracking](ISSUE_TRACKING.md) records the internal tracker,
GitHub issue mappings and recovery status.

## Current development status

The public baseline is [0.23.0](https://github.com/uibcdf/smonitor/releases/tag/0.23.0).
The latest internal checkpoint reviewed here is
[0.27.0](https://git.uibcdf.org/MolI/smonitor/src/tag/0.27.0) at `ae7dd11`.
Its [candidate validation](implementation_plan.md#0270-candidate-validation)
belongs to `8c3f8df`. Later source changes need their own evidence.

- Start with the [current work and acceptance checks](implementation_plan.md#current-work).
- See the [API review](api.md) and [event model](event_model.md) for
  profile precedence, handler ownership and scoped catalog receipts.
- See the [Recorda boundary review](recorda_review.md) for diagnostic evidence,
  caller-owned outcomes and review triggers.
- Track [source validation and Sentinel replay](https://git.uibcdf.org/MolI/smonitor/issues/51)
  separately from [consumer receiving](https://git.uibcdf.org/MolI/MolSysSuite/issues/159).
- When switching revisions in an editable checkout, run
  `python -B -m versioningit --write` before producing evidence. Compare
  `smonitor.__version__` with `python -B -m versioningit` and record the full
  Git commit. A tracked source change can leave the ignored build marker stale.

The dated checkpoints that follow describe earlier revisions. For a new
candidate use the [Linux validation procedure](../devtools/README.md#manual-linux-validation-on-ixtlilton).

## Development checkpoint (2026-11-30)

Private Forgejo `main` includes the Sentinel viewer, live history, profiling
comparisons and attempt-scoped diagnostic guidance. The internal `0.24.0` tag
records the Sentinel development checkpoint at `25cd1e6`. The public package
baseline is `0.23.0`. [Internal tag](https://git.uibcdf.org/MolI/smonitor/src/tag/0.24.0) ·
[Public release](https://github.com/uibcdf/smonitor/releases/tag/0.23.0)

Commit `38724ea` adopts `policy-v1.6.0` and includes regression checks for
citation metadata and Sentinel snapshots. Validation on Ixtlilton in
`MolI_dev@3.14` passed 1,076 tests, 92.10% branch coverage, seven strict-schema
checks, Ruff, Sphinx and an isolated wheel install. [Integrated commit](https://git.uibcdf.org/MolI/smonitor/commit/38724ea58bff660fea3d9b695e4ccabac55919fa) ·
[Validation receipt](https://git.uibcdf.org/MolI/smonitor/issues/1#issuecomment-12613)

Use the [manual Linux validation procedure](../devtools/README.md#manual-linux-validation-on-ixtlilton)
for the next candidate. Forgejo's inherited policy workflow failed before
starting a job. The shared Forgejo rollout remains paused. [Actions run](https://git.uibcdf.org/MolI/smonitor/actions/runs/66) ·
[Forgejo CI tracking](https://git.uibcdf.org/MolI/MolI-git/issues/9)

The guided JupyterLab pilot and `molsys-ai-agent` integration are on hold. The
implementation plan retains the criteria for both pilots. [Sentinel adoption plan](implementation_plan.md#sentinel-adoption-plan)

## Development checkpoint (2026-11-28)

Private Forgejo `main` is the development line. The runtime work recorded
here is integrated through [`4201be6`](https://git.uibcdf.org/MolI/smonitor/commit/4201be63513c13d9859b1a78c1a43fa8a5a8e655).
This checkpoint also receives the [Forgejo report workflow](https://git.uibcdf.org/MolI/smonitor/commit/760d411e9d9abd1a0e0825f0146e76d5271c2d50)
and the [development dependency on Rich 15 or newer](https://git.uibcdf.org/MolI/smonitor/commit/d59a4f1a9c38efb37fb15a0265c97a703b880e30).
The 0.23.0 publication receipts below establish the public baseline.

### Work integrated since 0.23.0

| Area | Integrated work | Record |
| --- | --- | --- |
| Support and CLI | Use one selected project configuration, redact copied fields throughout bundles, and compare rich or identity bundles. Identity selection can scope a comparison to one correlation ID. | [CLI and redaction](https://git.uibcdf.org/MolI/smonitor/commit/428b4224c5ce6534b9c0bc6975ce66f0475319ff), [identity comparison](https://git.uibcdf.org/MolI/smonitor/commit/2d19efdece6dadb5587fed3698e468f7a5e2b9de), [correlation selection](https://git.uibcdf.org/MolI/smonitor/commit/44b144df08a29a17dd81d1ceb9522d2dccbb4aff) |
| Runtime cost | Reduce work on ordinary synchronous signals and check whether a Python log record is admitted before formatting it. | [Signal path](https://git.uibcdf.org/MolI/smonitor/commit/af73c3ced4f5b32f6e301a8c1c929af9563988ea), [logging bridge](https://git.uibcdf.org/MolI/smonitor/commit/879a12cab2fbe4719e6982ad227f40de71b0cbe3) |
| Profiling and capture | Apply timeline limits on reconfiguration, use up to 1,024 samples per timing key, and export timelines directly. Redundant-conversion telemetry honors enablement and capture restrictions. | [Timeline limits](https://git.uibcdf.org/MolI/smonitor/commit/44ec1769c61e82b0658ce94d68c47eb8a8f41b59), [timing samples](https://git.uibcdf.org/MolI/smonitor/commit/07d95fecdf06413e92a4083f160c886febb7cc78), [timeline export](https://git.uibcdf.org/MolI/smonitor/commit/3add4814600e123ffd536daa7ef7a00535fced6f), [conversion capture](https://git.uibcdf.org/MolI/smonitor/commit/9bbffdf7b6d8cf68f855cb8af9da495caa6bb98d) |
| Noise control | Validate rate limits, isolate their counters by rule, and expire idle groups. Keep error escalation visible, limit duplicate tracking to the latest 1,024 groups, and deliver pending summaries for retired groups. | [Rate rules](https://git.uibcdf.org/MolI/smonitor/commit/8000ddba69bb008d3b5996ccca22b789320b61c0), [rate expiry](https://git.uibcdf.org/MolI/smonitor/commit/bf092a2bece682f1aa2e1a2a760e6167559982f1), [escalation #38](https://git.uibcdf.org/MolI/smonitor/issues/38), [warning expiry #39](https://git.uibcdf.org/MolI/smonitor/issues/39), [duplicate bounds #40](https://git.uibcdf.org/MolI/smonitor/issues/40) |
| Dispatch and retained events | Skip active callbacks during nested delivery on the same thread. Use one snapshot for the report and bundle rows and keep steady-state writes to a full buffer constant-time. | [Dispatch #41](https://git.uibcdf.org/MolI/smonitor/issues/41), [retained history #42](https://git.uibcdf.org/MolI/smonitor/issues/42) |
| Startup | Load UUID, hashing, and platform inspection when first used. Median import CPU fell from 59.1 to 54.0 ms in 13 fresh Python 3.14.10 processes per revision with warmed bytecode and a build-version fixture. | [Project C slice #43](https://git.uibcdf.org/MolI/smonitor/issues/43) |

### Direction and validation

Project B's offline HTML renderer for one existing bundle was the next
deliverable at this checkpoint. Later Sentinel work is described in the
[implementation plan](implementation_plan.md#next-development-steps).

Use `MolI_dev@3.14` for local development checks. This checkpoint passed 328
selected tests under Python 3.14.10, including the collective integration,
along with Ruff and the developer-guide index checks. The
[collective evidence pack](collective_evidence_pack.md) records the tested
source, inputs and commands.

The workflow still called `policy-v1.5.4` at this checkpoint. The later
Ixtlilton run and policy adoption are recorded in the
[2026-11-30 checkpoint](#development-checkpoint-2026-11-30).

## Recommended Reading Order
0) `../SPEC_SMONITOR.md` — Product scope, architecture, and roadmap decisions.
1) `architecture.md` — High-level architecture and goals.
2) `event_model.md` — The event schema and handler contract.
3) `api.md` — Public exports, behavior and review scope.
4) `implementation_plan.md` — Phased implementation checklist.
5) `integration_notes.md` — How to integrate with arg_digest, dep_digest, and MolSysMT.
6) `../standards/SMONITOR_GUIDE.md` — Canonical guide to sync into ecosystem repos.
7) `../SUPPORT.md` — Project support and incident-handling policy.
8) `../docs/content/user/library-integrators/ai-agents-workflow.md` — Integrator contract for AI/LLM-enabled workflows.
9) `discovery_and_adoption_strategy.md` — Strategy to maximize third-party discovery and adoption (humans + agents).
10) `collective_evidence_pack.md` — Cross-repo evidence handoff for collective 1.0 closure.
11) `warning_baselines_under_parallel_test_runs.md` — Why a warning-count gate needs a deterministic test distribution.
12) `reporting_protocol.md` — **Normative.** How a defect or a proposal enters, is worked on, and closes.
13) `pending_bugs/`, `pending_proposals/`, `archive/` — The report queues. Indexes are generated.
14) `templates/report.md` — The template both queues use.
15) `operability_evidence_2026-09-08.md` — Exit criterion 5, confirmed against a real suite.
16) `conda_release_routes.md` — Pre-tag choice and evidence for direct versus staged Conda publication.
17) `resource_lifecycle_review.md` — Bounded tool/resource evidence and remaining owner review.

## Scope
These documents track implementation details. Product-level decisions and
historical context live in `SPEC_SMONITOR.md`.

## Verified releases and historical milestones
- **Public 0.23.0 qualification (2026-11-10).** The
  [release](https://github.com/uibcdf/smonitor/releases/tag/0.23.0) includes
  explicit provider binding, corrected executable signal examples,
  opt-in selected-call observation and Linux process-family/resource observation.
  All twelve source and twelve installed cells pass. Existing diagnostics
  support Python 3.11–3.14; the new call backend requires GIL-enabled CPython
  3.12–3.14 and process observation requires Linux `/proc`. The public
  `smonitor-0.23.0-py_0.tar.bz2` file has SHA-256
  `32f6bff5056a2af967caf676840b4b65ba0e9d370879637cfd60579681755e35`.
  Exact-file promotion, independent main-label/solver checks and clean public
  Python 3.14.10 receiving pass. [#67](https://github.com/uibcdf/smonitor/issues/67)
  and the [retained receipts](validation/data/release_0_23_0/receipt.json) record
  source, installed, public and client-receiving scope separately.
  MolSysSuite [#183](https://github.com/uibcdf/molsyssuite/issues/183) owns the
  release notice; guide delivery and any selected consumer adoption retain
  their linked owners. See the maintained
  [observation contract](../docs/content/developer/observation.md) for sampling,
  identity, privacy, availability and cleanup limits.
- **Historical 0.21.0 qualification (2026-10-14).** The exact candidate
  `066b69cad8896cdc126d5586fd53268af4ea6490` passed the twelve-cell
  [source](https://github.com/uibcdf/smonitor/actions/runs/38524363789) and
  [installed](https://github.com/uibcdf/smonitor/actions/runs/38525100772)
  matrices. [Exact-file promotion](https://github.com/uibcdf/smonitor/actions/runs/38525755012)
  published `smonitor-0.21.0-py_2.tar.bz2` with SHA-256
  `62b6cbae37f7fa06374af87923792f00253020955d000294b1a7d37eb9d04e56`;
  the [stable GitHub Release](https://github.com/uibcdf/smonitor/releases/tag/0.21.0)
  and public Conda index were verified. Builds `py_0` and `py_1` remain in
  staging only; they were superseded before the immutable tag.
- **Python 3.14 milestone: 0.16.0 (2026-09-21).** Its twelve-cell hosted matrix,
  exact-file Conda promotion and clean Linux Python 3.14 installation established
  MolSysSuite admission. The source Release is archived by Zenodo as version DOI
  `10.5281/zenodo.22872342`; that milestone does not imply native-package proof.
- **Conda release routes.** `0.17.1` provided the first hosted direct-route proof,
  closing `uibcdf/smonitor#20`; `0.20.0` used the staged route with a complete
  installed matrix. Follow [`conda_release_routes.md`](conda_release_routes.md)
  for the route contract; shared criteria remain with `uibcdf/molsyssuite#27`.
- Core scaffold, manager/context, and `@signal` implemented.
- Emitters for warnings/logging/exceptions implemented.
- Policy engine implemented with routing, filtering, rate limits, sampling,
  and transforms (`set`, `set_extra`).
- Console/file/json handlers implemented (plain) + optional rich handler.
- `MemoryHandler` added for in-memory buffering.
- Config discovery + merging for `_smonitor.py` implemented.
- CLI added for validate/report/export; config validation hardened.
- Event schema validation (dev/qa) and strict SIGNALS enforcement.
- CODES templating and SIGNALS soft enforcement.
- Profiling expanded (timeline, sampling, spans, export).
- Signal profiling now carries optional structured frame context and tag-aware timing summaries in reports/timeline, plus opt-in slow-signal events for QA/developer workflows.
- Human-readable handlers now apply profile-aware truncation to large structured payload fragments.
- Local bundle export (CLI + event buffer).
- Test suite expanded with sensitive-path coverage for manager/policy/handlers/CLI.
- Ecosystem integration completed (MolSysMT, MolSysViewer, ArgDigest, DepDigest, PyUnitWizard).
- Shared collective E2E module added: `tests/e2e/test_collective_error_path.py` (cross-repo error-path baseline).
- Documentation architecture migrated to MyST with role-based routes:
  integrators, end users, showcase scenarios, and contributor path.
- Standards pack published for ecosystem adoption (`standards/`), including
  end-user rescue/docs templates and sync policy.
- Published versions remain pre-1.0 stabilization checkpoints; the live release
  link and owning release receipts above carry current publication status.
- **The seven `1.0.0` exit criteria were met at the 2026-09-08 checkpoint.**
  Criterion 5 -- operability confirmed in a real workflow -- closed with
  `operability_evidence_2026-09-08.md`, which found the defect fixed in `#11`.
  Reassess the current open issues before declaring the final 1.0 release ready.
- Historical quality snapshot (2026-09-08): full pytest suite green (435 tests), `ruff check .` clean on an
  unbuilt checkout, line-rate 0.9728, branch-rate 0.9419. Remote CI green across CI, QA CI and Docs CI.
- At the 2026-09-08 checkpoint, the canonical guide was byte-identical in nine
  repositories. `devtools/sync_smonitor_guide.py` now audits copies read-only;
  MolSysSuite's registered synchronizer owns delivery.

## Operational Stabilization Plan (Toward 1.0.0)
1. Track stabilization fixes and the selected advances of Projects B and C in
   [the implementation plan](implementation_plan.md#current-work).
2. Weekly operation loop:
   - review CI failures in SMonitor and integrated libraries,
   - review recurring incident codes/signals,
   - review quality of support bundles.
3. Required PR gates:
   - `pytest` full suite,
   - docs build (`make -C docs html`),
   - QA CI package smoke (`sdist`/`wheel` + install + CLI check).
4. Freeze rules:
   - no breaking API changes in public exports,
   - no semantic repurposing of existing diagnostic codes.
5. Exit criteria for `1.0.0`:
   - no open high-severity bugs in SMonitor,
   - sustained CI stability across defined matrix,
   - ecosystem smoke checks validated,
   - diagnostic operability plan below implemented and validated in at least one real cross-library workflow.

## Remaining Focus (Pre-1.0)
- Keep coverage >=90% while prioritizing correctness/contract stability over percentage gains.
- Keep branch-rate >=92% in CI as stabilization floor.
- Final consistency sweep across `README`, `SPEC`, `devguide`, and Sphinx docs.
- Refresh candidate-specific operability evidence using the collective workflow.
- Keep docs, standards and user guides synchronized as the feature set stabilizes.

## Version 1.0 Emphasis
- Operational stability and compatibility are release blockers.
- Adoption/discovery execution is tracked in `implementation_plan.md` under:
  `1.0.0 Adoption & Discovery Plan`.

## Stabilization closure checklist

Pre-`1.0.0` stabilization should only be considered closed when all of the following are true:

1. `main` is clean and internally consistent.
   - no relevant pending core changes;
   - `README`, `docs`, `devguide`, and `standards` are synchronized.
2. Full local validation remains green.
   - `ruff check .`
   - `PYTHONPATH=. pytest -q`
   - `PYTHONPATH=. pytest -q --cov-config=.coveragerc --cov=smonitor --cov-report=term --cov-report=xml`
3. Remote CI is green in a sustained way.
   - several consecutive successful runs on the main workflows;
   - no new flaky failures in primary gates.
4. No open high-severity bugs remain in SMonitor.
   - nothing breaking public contracts, bundles, profiles, CLI, or support/triage flows.
5. Operability is confirmed in at least one real workflow.
   - a real CI/support flow demonstrates value from fingerprints, runtime identifiers, triage summaries, bundle comparison, and dual human/agent output.
6. No further API changes are clearly required.
   - no missing canonical fields;
   - no public signatures that need redesign before freeze.
7. A short observation period passes without structural friction.
   - real usage does not reveal new design-level issues.

## Historical implementation checkpoint
- This profiling and diagnostics checkpoint included structured `extra_factory` signal context, `timings_by_tag`, opt-in slow-signal events, and profile-aware truncation in human-readable handlers.
- Integration helpers now include a canonical `context_extra(...)` builder for common structured diagnostic fields.
- `report()` and bundle exports now expose triage-oriented summaries for event codes, categories, and recent slow-signal activity.
- Optional coalescing for repeated transient warnings is now available via `warning_coalesce_window_s`.
- Machine-oriented JSON output now includes a normalized payload section for stable cross-library QA ingestion.
- Retry and causal metadata now have canonical fields in `context_extra(...)`, normalized JSON output, and coalesced warning summary events.
- Runtime identifiers are now explicit and tested: managers generate stable opaque `run_id` and `session_id` values by default, allow explicit overrides, and expose them for bundle/report correlation workflows.
- Incident classification and decision metadata are now canonical in `context_extra(...)` and promoted through normalized JSON payloads.
- Structured `evidence` is now first-class in canonical payloads for support and CI triage.
- Duplicate-policy noise reduction is now available by incident fingerprint via `duplicate_policy`.
- Local bundle comparison is now available through `compare_bundles(...)` and `smonitor compare ...`, including new/disappeared/recurrent fingerprint summaries and count deltas.
- Events and JSON exports now carry an explicit `human_summary` block alongside the normalized machine payload so support handoff stays readable without weakening agent determinism.
- The March 2026 implementation checkpoint recorded passing local validation
  with these commands:
  - `ruff check .`
  - `PYTHONPATH=. pytest -q`
  - `PYTHONPATH=. pytest -q --cov-config=.coveragerc --cov=smonitor --cov-report=term --cov-report=xml`
