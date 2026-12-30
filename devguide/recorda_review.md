# Recorda review for SMonitor

Reviewed on 2026-12-29 under [SMonitor #58](https://git.uibcdf.org/MolI/smonitor/issues/58)
and [MolSysSuite #139](https://git.uibcdf.org/MolI/MolSysSuite/issues/139).
The reviewed families are **outside** SMonitor-owned Recorda capture. SMonitor
supplies diagnostic and timing evidence. The application or scientific provider
owns the operation, its native outcome and the use of that evidence.

## Decision owners

| Public operation | Evidence SMonitor establishes | Owner of the scientific decision |
| --- | --- | --- |
| `@signal`, catalog resolution, emission, routes and filters | Catalog identity, delivery and policy decisions about visibility. A decorated call retains its native result or exception. | The caller or wrapped provider owns the method, inputs, result and exception. |
| `observe_diagnostics` and bounded identity bundles | Selected catalog receipts after policy, including overflow, disabled monitoring and other coverage gaps. | The application associates the receipt with its operation and decides whether the available evidence is sufficient. |
| Spans, discovery, selected-call observation and profiling policy comparisons | Performance measurements, selected calls and coverage against caller-supplied limits or references. | The application owns the workload, the timing requirements and any scientific acceptance decision. |
| Bundles, offline Sentinel and `compare_attempt_guidance` | Retained evidence and caller-provided guidance. The `retry_check` field reports the supplied independent check, including when no result was supplied. | The caller chooses whether to retry, performs the retry and verifies the result. |

A warning may be filtered, its observation may be incomplete, and a successful
retry may retain no diagnostic event. Use `operation_id` to associate scoped
evidence when the application supplies one. The corresponding Recorda identity
and journal belong to the caller's declared operation. A diagnostic, bundle or
timing policy result provides evidence for that operation.

## Evidence at the provider boundary

The receiving check used Recorda source
`90017534c0d4019111f143f5b25c0301a901bb5a`, ArgDigest source
`6401c8dbf25f93af38cbf04cf4c528d3d7b97e8a` and SMonitor runtime
`16ce5317b0494ec461125d03bd6f001720f2820f` on Linux x86-64, CPython 3.14.10,
with Pytest Receptor 1.2.2. The execution checked the import origins. The
review applies to these source paths and to the operation families above.

Run the following in the SMonitor checkout.

```bash
python -B -m pytest --receptor=llm \
  tests/test_observe_diagnostics.py tests/test_nested_signal_filtering.py \
  tests/test_signal_passthrough.py tests/test_capture_policy.py \
  tests/test_identity_bundle.py tests/test_attempt_guidance.py \
  tests/test_cli_profiling_policy.py
```

The 181 cases covered ordinary outcomes, nested and simultaneous observations,
filtered delivery, a handler replacement, incomplete capture, detached
exports and separately verified retry results.

With the same Python environment, set `smonitor_checkout`,
`recorda_checkout` and `argdigest_checkout` to the absolute source paths.
Use a private temporary directory for provider tests and journals.

```bash
(
  cd "$recorda_checkout" || exit
  RECORDA_TEST_SMONITOR=1 \
    PYTHONPATH="$smonitor_checkout:$recorda_checkout/src:$argdigest_checkout${PYTHONPATH:+:$PYTHONPATH}" \
    python -B -m pytest --receptor=llm \
      tests/test_call_record.py tests/test_call_observations.py tests/test_smonitor_recovery.py
)
```

The 20 cases exercised an ordinary call, a caller-owned session, nested and
excluded operations, suppressed outputs, successful and failed calls, and
reopening operations by ID. In the receiving adapter check, an application
operation captured only its approved, delivered catalog diagnostic. The reopened
journal described the native success or the original application exception.
Simulated storage failures exercised recovery diagnostics without exporting
private payloads. The SMonitor-side review introduced no additional capture
provider or application dependency.

The current Recorda adapter uses a bounded handler. Its migration to scoped
catalog receipts, including replacement of that handler and a distinction
between admission and handler delivery, is tracked by its owner.
[Recorda #27](https://git.uibcdf.org/MolI/recorda/issues/27)

## Review trigger

Repeat the ownership review when a public family, provider or recording
capability changes, especially if SMonitor starts choosing a scientific method,
deciding persistent scientific acceptance, or performing and verifying retries.
For a qualifying operation, exercise the native call, recorded child identities,
capture policy, representative failure and reopening by ID. Keep journals and
raw evidence private. [Suite verification procedure](https://git.uibcdf.org/MolI/MolSysSuite/src/branch/main/devguide/recorda_review.md)
