# smonitor Developer Guide — Implementation Plan

## Current work

The internal `0.27.0` checkpoint and earlier plans below are historical.
Track the current candidate in [MolI/smonitor#51](https://git.uibcdf.org/MolI/smonitor/issues/51).
Use the [manual procedure](../devtools/README.md#manual-linux-validation-on-ixtlilton)
to qualify the exact revision. Record partial checks separately.

| Area | Implementation | Acceptance evidence |
| --- | --- | --- |
| Native diagnostics and configuration | `dd46d28` for MolI/smonitor#47–49 | Disabled capture preserves native output. The documented handlers deliver to console and JSON. Selecting a profile activates the correct project block. |
| Routed identity | `6e9a778` for MolI/smonitor#50 | The JSON stream, buffer and report group a transformed event with the equivalent direct event. |
| Operation receipts | `dc266fc` for MolI/smonitor#46 | Interleaved calls keep their own receipts and handler changes preserve observation. Track [consumer checks](https://git.uibcdf.org/MolI/MolSysSuite/issues/159) independently. |
| Report cost | `284ee10` | Reproduce the [report measurement](#report-measurement) and check ranking ties, bounded recent lists and bundle consistency. |
| Structured redactions | `a78e7ee`, `fc6ba32` for MolI/smonitor#52 | Search fresh file and directory exports for synthetic labels and compare captures with different omissions. |
| Retained history | `e8b7904`, `75b595f` for MolI/smonitor#53–54 | Preserve delivery and old rows on copy failure. Edit a snapshot during another write and verify later evidence. See [retention and read cost](#retention-and-read-cost). |
| Filtered events | `de39df8` for MolI/smonitor#55 | Keep the preview by default. Measure [filtered event cost](#filtered-event-cost) and verify outer errors still reach handlers. |
| Attempt guidance | `ee9e758` for MolI/smonitor#56 | Compare one or two captures with combined omissions. Verify the [retry result](#molsysmt-retry-check) independently. |
| Selected call costs | `8dca858`, `75a02e6` for MolI/smonitor#57 | Reconcile parent and child clocks, isolate an extra call and repeat the [contact analysis](#selected-call-control). |
| Call discovery | `ab4f32d`, `ff05793` for MolI/smonitor#60 | Find late candidates, withhold partial rankings and [repeat the control using package names](#automatic-call-discovery). |
| Discovery cost | `d5a2022` for MolI/smonitor#61 | [Compare both revisions](#discovery-cost) and verify counts, clock choice and recursive attribution. |
| Selected discovery entries | `d14dd60` for MolI/smonitor#65 | [Measure entry cost](#discovery-entry-cost) and verify live namespaces, clock choice and capture restrictions. |
| Profiling reports | `b02d362` for MolI/smonitor#66 | [Measure repeated reports](#profiling-report-cost), new samples and atomic bundles. Check exact percentiles after window rotation. |
| Focused observation | `88f71cf`, `9a99c97`, `2d103ce` for MolI/smonitor#62–63 | [Measure selected calls](#focused-observation-cost), check object identity and keep unrelated properties untouched. |
| Selected clocks | `fb87b83`, `9af50aa`, `b36fe49` for MolI/smonitor#64 | [Compare modes](#compare-observation-modes) with fixed targets. Check missing clocks, valid zero durations, replay guidance and scientific results. |
| Sentinel | [Session audit](#molsysmt-session-audit) | Record the exact software revisions, output agreement and evidence gaps. A second maintainer must record an independent replay before closing the adoption check. |

### Compare observation modes

Follow the [focused benchmark procedure](#focused-observation-cost) with
the script from `9af50aa`. Two fresh interpreters per revision on Linux
with Python 3.14.10 produced the following median process CPU costs per
nested pair in microseconds. Both checkouts used dependency tracking.

| Per-call clocks | `2e21cde` µs | `fb87b83` µs |
| --- | ---: | ---: |
| Neither | 6.89–7.03 | 6.82–6.90 |
| Elapsed time | Unavailable | 8.41–8.45 |
| Thread CPU time | Unavailable | 12.33–12.79 |
| Both | 13.83–13.90 | 13.71–14.33 |

These are local observations. To measure the effect on the
[automatic contact control](#automatic-call-discovery), use a new private
directory per process and keep the same software and scientific inputs.

```bash
python -B benchmarks/sentinel_molsysmt_bottlenecks.py "$trajectory" "$mode_dir" --discover --compare-modes
```

Each process discovers targets once. The control runs the repeated
calculation three times per scope and checks every map and count against
the reference. Ten orders balance each condition's position and immediate
predecessor. The control verifies identical function and dependency counts
and unwinds across all monitored scopes. It saves the last capture of each
mode in `mode-*.json`. Check that the same functions were selected across
processes. Compare the scientific digests to the explicit control.

Read process CPU per analysis from `modes.json`. Each sample includes
entry, exit and output checks. Scope construction, report export and
ranking fall outside the interval. Estimate additional CPU by subtracting
the unobserved mean (`plain`) from each monitored mean. Report total costs
alongside any change in overhead. Keep the application output and the
observer cost as separate checks.

### Focused observation cost

Run [the benchmark](../benchmarks/selected_call_cost.py) from `2d103ce`
with both checkouts. Use absolute paths from outside the source tree.

```bash
PYTHONPATH="$checkout" python -B "$script"
```

The following ranges cover two fresh interpreters per revision on Linux
with Python 3.14.10 in base, candidate, candidate, base order. The script
reports median process CPU per operation in microseconds across five scopes
of 4,000 operations. The empty scope control measures entry and exit after
construction over 21 scopes. The receiver cases call the last of 32
selected objects. All values include the underlying operation.

| Operation | `46bd386` µs | `2d103ce` µs |
| --- | ---: | ---: |
| Nested pair, both clocks | 17.89–18.17 | 12.67–14.18 |
| Nested pair, dependency tracking | 19.38–19.54 | 13.89–13.95 |
| Nested pair, counts | 9.99 | 6.11–6.68 |
| Unrelated exception | 1.81–1.84 | 0.92 |
| Bound method | 18.86–20.38 | 8.94–8.97 |
| Native method | 30.80–33.37 | 8.99–9.02 |
| Empty scope with 26 targets | 58.61–59.78 | 57.56–58.05 |
| Discovery control | 6.08–6.21 | 6.14–6.22 |

For a workload comparison, run the [automatic contact control](#automatic-call-discovery)
in base, candidate, candidate, base order and then in reverse revision
assignments. Use the same script and fixtures in fresh processes. In each
`cost.json` subtract plain CPU from focused CPU to estimate the additional
cost. Also compare `scope_process_cpu_ns` for all three longer observations.
Check the [explicit selection](#selected-call-control) separately in the
first ordering. Reconcile target labels, counts, unwinds, dependency
counts, callbacks and scientific digests before interpreting timing changes.

### Profiling report cost

Run the [timing benchmark](../benchmarks/timing_summary_cost.py) from
`b02d362` with each checkout in a fresh process. Use the same script and
set `PYTHONPATH` to the checkout. It fills 1,024 samples per timing series
and disables timeline retention. The benchmark checks exact P50 and P95
against a sorted sample and compares an atomic bundle with the report.

Two processes per revision on Linux, CPython 3.14.10 and CPU 12 ran in
base, candidate, candidate, base order. Each process reports its median
CPU time over five groups of reads or writes. Atomic bundles include
collection, encoding and private file publication.

| Operation | `e5520d4` ms | `b02d362` ms |
| --- | ---: | ---: |
| Report with 8 unchanged series | 1.27–1.28 | 0.036–0.045 |
| Report with 128 unchanged series | 20.06–20.69 | 0.240–0.278 |
| Atomic summary bundle with 128 unchanged series | 21.54–21.63 | 1.43–1.56 |
| Write to four of 128 series and report | 19.76–19.89 | 0.83–0.93 |
| Write to all 128 series and report | 19.47–19.78 | 21.12–21.54 |

Recording one timing took 0.73–0.79 µs on the base and 0.74–0.78 µs on
the candidate with 128 series. Filled windows with randomized durations
exercise repeated sorts. The saving depends on how many timing series
receive new samples between reads. Check the real checkpoint measurements
and installed validation in [MolI/smonitor#51](https://git.uibcdf.org/MolI/smonitor/issues/51).

### Discovery entry cost

Use [the discovery benchmark](../benchmarks/discovery_cost.py) and the
[fresh-process procedure](#discovery-cost). On CPython 3.14.10, the
following ranges are from four processes per revision on CPU 12 in
base, candidate, candidate, base order followed by the reverse. Each
process reports median CPU time per operation in nanoseconds over five
scopes.

| Operation | `6f402c2` ns | `d14dd60` ns |
| --- | ---: | ---: |
| Nested pair, elapsed time | 4,794–6,130 | 4,349–4,690 |
| Nested pair, thread CPU | 8,076–8,807 | 7,335–8,456 |
| Nested pair, counts | 3,972–4,509 | 3,704–4,155 |
| Pair plus 48 unrelated calls | 30,819–31,722 | 30,045–33,469 |
| One unrelated call | 527–590 | 527–570 |

Repeat the [automatic contact control](#automatic-call-discovery) in
both revision orders. Compare discovery CPU and unobserved CPU in each
`cost.json`. Verify the shortlist, call counts, coverage and science
independently of the timing. The measurements apply to the host and
workloads tested. [Validation record](https://git.uibcdf.org/MolI/smonitor/issues/51)

### Discovery cost

Use [the same benchmark](../benchmarks/discovery_cost.py) from `d5a2022`
with each checkout. Run from outside the checkouts, using absolute paths
for the selected source directory and the script.

```bash
PYTHONPATH="$checkout" python -B "$script"
```

On Linux with CPython 3.14.10, the following ranges cover two fresh
interpreters per revision in base, candidate, candidate, base order.
The script reports median process CPU per operation in nanoseconds
across five scopes. It times the operation and the observer callbacks.
Scope setup, shutdown and ranking fall outside these intervals.

| Operation | Repetitions per scope | `8d7bbd7` ns | `d5a2022` ns |
| --- | ---: | ---: | ---: |
| Nested pair, wall time | 2,000 | 20,377–21,156 | 6,239–6,252 |
| Nested pair, thread CPU | 2,000 | 20,365–21,279 | 9,945–10,106 |
| Nested pair, counts | 2,000 | 12,488–12,505 | 5,164–5,232 |
| Pair plus 48 unrelated calls, wall time | 1,000 | 56,666–57,897 | 37,644–37,658 |
| One unrelated call | 40,000 | 734 | 642–645 |

Use the [automatic contact control](#automatic-call-discovery) in the
same revision order to include setup, shutdown and ranking. Compare
`cost.json` across fresh output directories. Verify the selected label
set, each call and unwind count, coverage, selected relationships and
each scientific digest. Ranking order and clock values may vary.
The controls measure instrumentation overhead on this host. They do
not establish a change to the underlying scientific algorithm.

### Automatic call discovery

Run the [selected call control](#selected-call-control) again with
a fresh output directory and automatic selection.

```bash
python -B benchmarks/sentinel_molsysmt_bottlenecks.py "$trajectory" "$discovery_dir" --discover
```

The pilot approves the driver, `molsysmt.structure` and `pyunitwizard.api`.
The scan ranks up to 32 candidates by elapsed time excluding selected
children. Check the names and counts in `discovery.html`. The three comparison
scopes reuse the same code objects. Only after selection does the control
check for the expected increase and decrease in `get_contacts` calls and
its incoming selected relationship. Compare every digest with the manual
control. This tests the ability to find a known change independent of clock
order.

`cost.json` records process CPU per analysis for three additional scopes
after warm-up. Each runs three analyses with the repeated calculation,
including output checks and scope entry and exit. Inspect the unmonitored,
discovery and focused costs separately. The discovery callback also runs
on Python entries outside those namespaces.

To isolate the two eligible calls, follow the same fresh-interpreter
procedure as below with [the script](../benchmarks/selected_call_cost.py)
from `ab4f32d`. On the shared Linux host with Python 3.14.10, the default
observer took 21.97–23.10 µs per pair at `db16716` and 19.67 µs in both
candidate runs at `ab4f32d`. Dependency tracking took 23.58–24.13 µs and
19.15–19.41 µs respectively. Automatic discovery took 20.65–21.05 µs.
These small runs describe this host and workload only.

### Selected call control

Use the same pinned fixture and thread limits as the
[MolSysMT session audit](#molsysmt-session-audit). Choose a new private
directory for the local observations. These are optional outputs.
The ordinary regression suite generates its own evidence in memory.

```bash
python -B benchmarks/sentinel_molsysmt_bottlenecks.py "$trajectory" "$cost_dir"
```

The control measures 12 analyses of 32 structures in each scope. The
baseline reuses the map when counting contacts. The second scope computes
the map twice and the third restores reuse. Verify 12, 24 and 12 calls
through `analysis.contacts` into `molsysmt.get_contacts`. Check the nested
calls into `pyunitwizard.get_value`. Compare `bottlenecks.html` for wall
time, `cpu.html` for thread CPU and `reuse.html` for the restored call count.
All three digests in `scientific.json` must agree. The control tests the
deliberate repeat in the driver. It makes no claim of redundant work
inside MolSysMT or PyUnitWizard.

For the observer cost, run `PYTHONPATH="$checkout" python -B "$script"`
in fresh interpreters with the same
[script](../benchmarks/selected_call_cost.py) from `8dca858`. Each run
takes the median CPU time across five scopes of 4,000 nested pairs.
In base, candidate, candidate, base order on Linux with Python 3.14.10,
the default observer took 20.80–21.25 µs per pair at `2688d69` and
18.80–19.93 µs at `8dca858`. With dependency tracking enabled the latter
took 20.09–20.68 µs per pair. These shared-host observations include
the two calls and their monitoring callbacks.

### Filtered event cost

Use the [event benchmark](../benchmarks/event_cost.py) from `de39df8` for
both revisions. Run `PYTHONPATH="$checkout" python -B "$script"` with
absolute paths in a new process for each run. The following ranges cover
two runs per revision on Linux with Python 3.14.10 in base, candidate,
candidate, base order. Each run takes the median CPU time per operation
across five samples on a shared host.

| Operation | `0d1744d` µs | `de39df8` µs |
| --- | ---: | ---: |
| Below threshold with preview | 20.09–20.33 | 16.15–16.29 |
| Below threshold with `preview_filtered=False` | Unavailable | 1.08–1.22 |
| Filtered exception in `@signal` | 43.52–48.30 | 10.42–10.62 |
| Warning without retention | 23.51–24.23 | 18.53–19.63 |
| Warning with retention | 33.38–34.08 | 29.05–30.60 |

The exception case includes raising and catching a controlled exception.
It preserves formatting and resolution callbacks before deciding whether
to construct the event. The explicit preview opt-out can skip those
callbacks for filtered emissions. Measure handlers and I/O separately.

### Report measurement

Run `PYTHONPATH="$PWD" python -B benchmarks/report_cost.py` against each
revision in a fresh interpreter. For the base revision, use the same script
by absolute path and point `PYTHONPATH` at that checkout. The script times
only report creation and measures peak traced Python allocation separately.
The workload uses distinct, actionable errors.

Two local Linux/Python 3.14.10 comparisons in alternating order gave the
following ranges. These are observations from a shared host.

| Events | Base `dd33233` CPU | `284ee10` CPU | Base peak bytes | New peak bytes |
| ---: | ---: | ---: | ---: | ---: |
| 0 | 15.86–16.10 µs | 14.85–15.45 µs | 3,376 | 3,704 |
| 50 | 218.80–222.25 µs | 185.48–188.19 µs | 12,512 | 13,288 |
| 3,000 | 12.98–13.64 ms | 9.06–9.17 ms | 1,002,008 | 598,352 |

Small reports allocate slightly more. At 3,000 events, bounded incident
lists and ranking reduce the measured peak by about 40%. The retained
frequency maps still grow with the number of distinct keys.

### Retention and read cost

Run `PYTHONPATH="$PWD" python -B benchmarks/event_cost.py` and the report
measurement above in separate fresh processes. Use the same scripts for
both revisions, setting `PYTHONPATH` to each source tree. On Linux with
Python 3.14.10, two measurements per revision in base, candidate, candidate,
base order gave these ranges of median process CPU time in microseconds.
The warning includes nested metadata. The nested case adds three
`@signal` frames. The buffer holds 3,000 events. No handler writes output.

| Operation | `0f3f888` µs | `75b595f` µs |
| --- | ---: | ---: |
| Silenced source | 1.79–1.80 | 1.77 |
| Below threshold | 18.98–23.28 | 20.20–20.32 |
| Warning without retention | 22.71–25.95 | 22.91–24.13 |
| Warning with retention | 45.44–48.05 | 34.09–34.95 |
| Nested warning without retention | 45.63–50.11 | 45.29–46.75 |
| Nested warning with retention | 89.34–92.95 | 68.67–69.68 |
| Latest nested event | 0.86–0.87 | 12.86–12.95 |
| Latest approved identity fields, no correlation filter | 40.31–40.99 | 7.51–7.56 |
| Report, 50 distinct actionable errors | 168–186 | 225–245 |
| Report, 3,000 distinct actionable errors | 8,298–8,568 | 8,303–9,118 |

Returning a detached nested event and copying incident rows costs extra
CPU. The small report's peak traced allocation rose from 13,288 to 18,704
bytes. The 3,000-event report peaked at 598,352 bytes on both revisions.
Use a bounded read when possible. Identity selection without a correlation
filter reads only the requested tail and the count. Correlation filtering
still scans the retained window. The timings are local observations.

### Independent Sentinel replay

Use the session command below in a fresh directory. Record the SMonitor and
MolSysMT commits, interpreter, trajectory identity, command and exit status.
Open the resulting history and check that all scientific hashes agree, the
controlled cutoff incident is identifiable, and the capped batch reports
insufficient evidence. Record any ambiguous action or missing prerequisite
in [#51](https://git.uibcdf.org/MolI/smonitor/issues/51). Keep raw scientific
data and rich bundles local.

## 0.27.0 implementation plan

Keep Sentinel useful during longer development sessions in MolSysSuite.
Build on the profiling policy and local history in the `0.26.0` checkpoint.

| Objective | Done when |
| --- | --- |
| Bound the cost of profiling distinct names. | A caller can opt into a cap. Retained series keep their measurements, and CLI and HTML report evidence affected by omitted samples. Measure capture CPU, export cost and retained series in a real MolSysMT workflow. |
| Publish complete history checkpoints. | Python and CLI exports can publish a single bundle atomically. Concurrent readers see a complete generation, a failed write preserves it, and replacing it requires an explicit overwrite. |
| Make a real audit reproducible by maintainers. | One command runs and checks a representative MolSysSuite workflow, preserves separate scientific, diagnostic and profiling results, and produces a Sentinel history. Validate the documented flow with maintainers during adoption. |

### MolSysMT retry check

Use the same local trajectory, environment and thread limits as the
[session audit](#molsysmt-session-audit). Choose a new private output path.

```bash
python -B benchmarks/sentinel_molsysmt_retry.py "$trajectory" "$retry_dir"
```

The control uses the first 32 structures. It expects the invalid 8 ps
cutoff to raise `MSM-ERR-ARG-001`. It then compares the corrected 0.8 nm
contact map with the 8 angstrom reference, element by element. The
comparison command reads a temporary rich capture from that session.
Check the output digests in `scientific.json`, the selected rule in
`retry.json` and the offline view in `retry.html`. The control requires
the threshold action to occur only in the first attempt. Its independent
array comparison supplies the retry check.

### MolSysMT session audit

Use the [session audit](../benchmarks/sentinel_molsysmt_session.py) in
`MolI_dev@3.14`. Set `trajectory` to the MolSysMT
`molsysmt/data/h5msm/traj_pentalanine.h5msm` file and `audit` to a new
output directory. Run with one CPU and one native thread per library.

```bash
export OPENBLAS_NUM_THREADS=1 OMP_NUM_THREADS=1 MKL_NUM_THREADS=1
export RAYON_NUM_THREADS=1 NUMEXPR_NUM_THREADS=1
python -B benchmarks/sentinel_molsysmt_session.py "$trajectory" "$audit"
```

Open `sentinel/index.html` in the resulting directory. The audit saves a
scientific SHA-256 in `scientific.json`, the diagnostic comparison in
`diagnostics.json`, and the per-span policy results in `profiling.json`.
The `runs` directory retains the metrics and final bundle for each case.
To watch the same directory on loopback once the reference exists, use
`smonitor history "$audit/runs" --reference reference --profiling-policy "$audit/policy.json" --serve`
after the audit. An instrumented process can then update its run with
atomic checkpoints. [Checkpoint usage](../docs/content/user/bundles-and-export.md#watch-saved-runs-locally)

The controlled session uses a distinct profiling name per analysis to reach
the cap and raises a known invalid-cutoff diagnostic after verifying the
scientific results. The short pilot ran 24 analyses of 32 structures in
each case. All three scientific hashes agreed. The capped case published
three intermediate checkpoints, retained 48 series and omitted 16 timing
records. The stable RMSD comparison stayed within tolerance and the last
batch returned insufficient evidence because of the limit. The retained
count for `MSM-ERR-ARG-001` changed from zero to one.
During a loopback run, Sentinel served 208 successful index requests and
the reader observed only complete bundles at 6, 12, 18 and 24 analyses.

In this one set of serial captures, CPU time per analysis was 173.40 ms
with capture off, 181.19 ms with unrestricted capture, and 180.19 ms in the
capped case. The reported workload CPU excludes the checkpoint writes.
Each intermediate checkpoint used a mean of 4.97 ms of CPU in that case.

A second run used 64 analyses of the same 32 structures, with checkpoints
after 16, 32 and 48 analyses. The scientific hashes and policy outcomes
again agreed with the expected controls. The capped capture retained 48
series and omitted 56 records, versus 104 series in the unrestricted
capture. The three measured CPU times per analysis were 185.40 ms off,
186.46 ms unrestricted and 189.02 ms capped, excluding direct checkpoint
write time. These are observations from individual sessions.

In a separate control, fresh processes recorded 64 timings for each of
4,096 distinct names with the timeline disabled. Capping the series at
128 reduced the median CPU for a summary export from 26.59 to 1.69 ms over
five writes. The capture peak RSS increase was 2.66 MiB without the cap
and below the measurement resolution with the cap. The capped report
counted the 253,952 omitted records.

### 0.27.0 candidate validation

The Ixtlilton run validated `8c3f8df23c88b60f27a6eb9d74551ebce6e6abea`
on Linux x86-64 with Python 3.14.10 in `MolI_dev@3.14`. MolSysMT
`a8bf1f17` ran 64 analyses of 512 structures in each of three processes.
All three scientific hashes agreed. The capped session published three
intermediate checkpoints at 16, 32 and 48 analyses.

| Capture | CPU per analysis | Retained series | Omitted timing records |
| --- | ---: | ---: | ---: |
| Profiling off | 268.98 ms | 0 | 0 |
| Unrestricted profiling | 278.07 ms | 104 | 0 |
| Capped at 48 series | 283.43 ms | 48 | 56 |

The three intermediate writes used 20.39 ms of CPU in total, recorded
separately from the analysis. RMSD stayed within tolerance (+0.95 ms P95).
The last batch returned insufficient evidence due to the series limit, and
the diagnostic audit recorded the controlled `MSM-ERR-ARG-001`.

The full suite passed 1,118 tests with 92.34% branch coverage and all seven
strict-schema tests. The 15 distribution input routes, Ruff and Sphinx
passed. The isolated wheel `0.26.0+2.g8c3f8df` passed the profiling cap,
the Python and CLI atomic export, and the Sentinel history checks. Its
SHA-256 is `f714025c3200cbd680a1fc28676d1a67f16d32e80a94c2f0fa09bc5b18e10bf9`.
The one-CPU unit took 1 min 56.149 s, peaked at 219.9 MiB and used zero swap.
[Ixtlilton coordination record](https://git.uibcdf.org/MolI/MolI-Infraestructura/issues/1)

Independent reproduction by another maintainer remains pending.

## 0.26.0 implementation plan

Use the same profiling policy from the terminal and Sentinel. Start from the
comparisons and the MolSysMT pilot in the `0.25.0` development checkpoint.

| Order | Implementation | Done when |
| --- | --- | --- |
| 1 | Expose the shared profiling comparison as JSON through `smonitor compare --profiling`. | The JSON and the Sentinel run comparison use the same P95 values, deltas and sample evidence. Missing and redacted data have explicit states. |
| 2 | Evaluate opt-in performance criteria for a selected workload and reference. | A caller can set the tolerance for a measured span. The result distinguishes within tolerance, outside tolerance and insufficient evidence. |
| 3 | Exercise the CLI on the saved MolSysMT pilot and repeat the applicable measurements. | A reference, a controlled slowdown and a limited sample case produce the expected outcomes. The scientific output still agrees and the exact candidate passes manual validation. |
| 4 | Show policy evidence in comparisons and filter the history by result. | The HTML and CLI agree, combined redactions apply, and unchanged live polls return empty HTTP 304 responses without reparsing bundles. |
| 5 | Run a collective diagnostic and profiling pilot. | An independent repeat, an added diagnostic, a slowdown, and a short capture preserve the scientific result while exercising the two policies independently. |

Keep collection explicit and retain the local workflow. Record the conditions
under which the timings can be compared before applying any thresholds.
[Terminal comparison pilot](#terminal-comparison-pilot)

The first delivery uses the same comparison in JSON and in Sentinel's run
viewer. Replaying the three saved MolSysMT groups through the CLI identified
`trajectory.rmsd` as the span with the largest measured increase among the
four instrumented stages in each group.
[Profiling comparison command](../docs/content/user/audit-cli.md#compare-saved-profiling-timings)

The second delivery evaluates explicit per-span P95 tolerances against a
selected reference after matching the profiling workload ID in both captures.
The command distinguishes a confirmed breach, checks within tolerance, and
insufficient evidence.
[Profiling policy command](../docs/content/user/audit-cli.md#check-saved-timings-against-a-policy)

A bounded MolSysMT smoke run used eight structures and eight repetitions
per measured mode. With a minimum of eight samples and a 0 ms increase
limit, the reference compared with itself passed and the controlled
slowdown exceeded the limit. The `trajectory.rmsd` P95 rose from 20.5 to
57.3 ms and the scientific output hashes agreed. A capture with two samples
and a `0.25.0` capture without a workload ID both returned insufficient
evidence.

### Profiling policy pilot

Use the [manual Ixtlilton procedure](../devtools/README.md#manual-linux-validation-on-ixtlilton)
for the full pilot and candidate checks. Run from the exact SMonitor checkout
in `MolI_dev@3.14`, with `molsysmt_checkout` pointing to the selected source
revision and `runs` to a new directory for the results.

```bash
export PYTHONPATH="$PWD:$molsysmt_checkout"
export OPENBLAS_NUM_THREADS=1 OMP_NUM_THREADS=1 MKL_NUM_THREADS=1
export RAYON_NUM_THREADS=1 NUMEXPR_NUM_THREADS=1
trajectory="$molsysmt_checkout/molsysmt/data/h5msm/traj_pentalanine.h5msm"
python -B benchmarks/sentinel_molsysmt_policy.py "$trajectory" "$runs"
```

The pilot starts each capture in a fresh process. It runs the reference,
an independent repeat, and the controlled slowdown for 24 repetitions
each over 512 structures. The short capture uses the same workload with
two repetitions. The pilot verifies matching scientific output hashes for
the three full captures and keeps the workload and fixture hash in each
`metrics.json`.

Before measuring, fix the `trajectory.rmsd` tolerance at 30 ms and the sample
minimum at 20. The previous pilot's slowdown increased the P95 by 53.8 to
64.4 ms. This limit is for the controlled experiment. The repeat should
return `0`, the slowdown `1`, and the short capture `3` with
`insufficient_samples`. The runner keeps `policy.json` and the three CLI JSON
results for review and exits unsuccessfully if a control misses its expected
outcome. [Pilot runner](../benchmarks/sentinel_molsysmt_policy.py)

With eight structures and eight repetitions, a 20 ms limit and a minimum of
eight samples, the independent repeat stayed within tolerance (−0.09 ms).
The controlled slowdown exceeded it (+40.21 ms), and the short capture
reported insufficient evidence (two samples). The three full-capture
scientific output hashes agreed.

### Exact-candidate validation

The Ixtlilton run validated `9c53b2f8d419dd8fbc3ac6bb8bdc537fa6f3c6cd`
on Linux x86-64 with Python 3.14.10 in `MolI_dev@3.14`. MolSysMT
`a8bf1f17` analyzed 512 structures. The reference, independent repeat, and
slowdown each recorded 24 samples and produced the same scientific SHA-256.
The P95 tolerance was 30 ms, with a minimum of 20 samples per run.

| Capture | `trajectory.rmsd` P95 | Change from reference | Samples | Policy result |
| --- | ---: | ---: | ---: | --- |
| Reference | 30.15 ms | | 24 | |
| Independent repeat | 28.66 ms | −1.49 ms | 24 | Within tolerance |
| Controlled slowdown | 85.60 ms | +55.45 ms | 24 | Outside tolerance |
| Short capture | 25.94 ms | −4.21 ms | 2 | Insufficient evidence |

The full suite passed 1,109 tests with 92.34% branch coverage and all seven
strict-schema tests. The collective pilot, 15 distribution input routes,
Ruff, Sphinx, and isolated package checks passed. The installed development
wheel `0.25.0+3.g9c53b2f` rendered the slowdown as outside tolerance. Its
SHA-256 is `4353b87a4a6b5f267219534889c2428ffc3ce44a69b3511144fd77e32bb5f79a`.
The one-CPU unit took 1 min 30.496 s, peaked at 220.3 MiB, and used zero swap.
[Ixtlilton coordination record](https://git.uibcdf.org/MolI/MolI-Infraestructura/issues/1)

### Policy results in the Sentinel history

The comparison and history use the CLI evaluator. The live server reads the
policy at startup and keeps the timings for its selected checks alongside
existing index summaries. [Sentinel usage](../docs/content/user/bundles-and-export.md#index-saved-runs-in-sentinel)

A Chrome check exercised the three result filters against the four collective
captures. Separate loopback measurements repeated the captures to build
histories of 4 and 96 runs. In each history, with and without the policy,
all 20 unchanged requests returned HTTP 304 with empty bodies and no bundle
reads. Replacing one capture reloaded that capture and updated the result.
The numbers are combined client and server CPU time in one process.

| Runs | Policy | Median unchanged poll | Single capture update |
| ---: | --- | ---: | ---: |
| 4 | Off | 1.05 ms | 2.70 ms |
| 4 | On | 1.05 ms | 2.58 ms |
| 96 | Off | 2.74 ms | 9.34 ms |
| 96 | On | 2.81 ms | 10.00 ms |

The [collective pilot](collective_evidence_pack.md#collective-diagnostic-and-profiling-pilot)
verified the diagnostic and profiling results independently against the same
passing scientific workflow.

### Profiling cost with many distinct names

A bounded Linux/Python 3.14.10 probe filled the 1,024-sample window for each
name through `Manager.record_timing`, with the timeline and handlers disabled.
Each case used a fresh interpreter and one CPU. The export CPU column is the
median of five summary-only writes after capture.

| Timing names | Peak RSS increase during capture | Export CPU | Bundle size |
| ---: | ---: | ---: | ---: |
| 8 | 0.00 MiB | 0.91 ms | 15,303 B |
| 128 | 0.62 MiB | 4.55 ms | 34,425 B |
| 1,024 | 7.97 MiB | 35.29 ms | 177,814 B |

The sampling window bounds memory per name. Generating names from values such
as iteration IDs grows the number of series. Prefer fixed names for
long-lived instrumented applications. These measurements used filled windows
and quantify the cost of that case.

## 0.25.0 implementation plan

Make local Sentinel comparisons show the evidence behind a change and measure
the cost of collecting and reading that evidence. Start from the internal
`0.24.0` checkpoint and the validated Forgejo `main` revision `38724ea`.
[Development checkpoint](README.md#development-checkpoint-2026-11-30)

| Order | Implementation | Done when |
| --- | --- | --- |
| 1 | Show diagnostic comparison evidence in `smonitor render --previous` and reuse it in history. | The view shows retained events, visible rows and count availability for both runs. Limited row exports keep valid retained counts. Redacted or missing counts stay unavailable. Tests cover rich bundles, sidecar rows and shared snapshots. |
| 2 | Show the sample evidence behind each P95 comparison. | The view identifies missing percentile pairs and limited or unknown sample counts. The recorded values remain visible with their workload caveat. A controlled slowdown ranks the affected span first by increase. |
| 3 | Make the MolSysMT comparison reproducible from the terminal and measure overhead. | A reference, a controlled slowdown and a limited capture reproduce the expected diagnostic and profiling outcomes. The scientific outputs agree. The record includes CPU and memory with capture off and on, export cost, and the cost of polling an unchanged local history. |

Keep capture explicit and the comparison available offline. Use the existing
bundle contracts and redaction rules. The JupyterLab recovery pilot and
`molsys-ai-agent` integration keep their own readiness criteria. Validate the
exact development candidate using the
[manual Ixtlilton procedure](../devtools/README.md#manual-linux-validation-on-ixtlilton).

The comparison views now show diagnostic coverage and P95 sample evidence.
A smoke run with eight structures and two repetitions per mode produced the
same scientific output in all four modes. The limited export kept the
diagnostic in its retained counts with zero event rows shown. Ten unchanged
history requests returned HTTP 304 with empty bodies.

The full Ixtlilton run validated `96885ec` with `MolI_dev@3.14` and
MolSysMT `a8bf1f17`. All 12 pilot runs used 512 structures and 24 repetitions.
Their scientific output hashes agreed. `trajectory.rmsd` had the largest P95
increase in each of the three groups. Its median P95 was 30.9 ms in the
reference and 91.8 ms with the controlled slowdown. Each limited export
retained `MSM-ERR-ARG-001` and showed zero event rows.

Across 30 alternating pairs in the same process, the median additional CPU
time for profiling and diagnostic capture was 5.94 ms per analysis (2.16%).
The middle half of the differences ranged from −0.91 to 12.21 ms. In the
separate-process runs, median peak RSS was 302.6 MiB with capture off and
302.9 MiB for the reference. The median reference export took 5.03 ms and
wrote 109,140 bytes. Conditional polling used a median 1.39 ms of combined
client and server CPU with four runs and 5.22 ms with 96. All 40 unchanged
requests returned HTTP 304 with empty bodies.

The exact candidate passed 1,080 tests with 92.15% branch coverage, all
seven strict-schema tests, Ruff, Sphinx and the isolated wheel check.
[Ixtlilton validation record](https://git.uibcdf.org/MolI/MolI-Infraestructura/issues/1#issuecomment-12767)

### Terminal comparison pilot

Use the local MolSysMT `traj_pentalanine.h5msm` fixture and the editable
`MolI_dev@3.14` environment. Record the exact SMonitor and MolSysMT source
revisions and the fixture hash. Run each mode in a fresh process on one CPU
with native threads limited to one. Use the Ixtlilton procedure for the
full measurement. [Pilot entry point](../benchmarks/sentinel_molsysmt.py)

```bash
export OPENBLAS_NUM_THREADS=1 OMP_NUM_THREADS=1 MKL_NUM_THREADS=1
export RAYON_NUM_THREADS=1 NUMEXPR_NUM_THREADS=1
for mode in off reference slowdown limited; do
    python benchmarks/sentinel_molsysmt.py "$trajectory" "$runs/$mode" --mode "$mode"
done
python -m smonitor.cli render "$runs/slowdown/bundle.json" \
    --previous "$runs/reference/bundle.json" --out "$runs/slowdown.html"
python -m smonitor.cli render "$runs/limited/bundle.json" \
    --previous "$runs/reference/bundle.json" --out "$runs/limited.html"
```

Set `trajectory` to the fixture path and `runs` to a fresh scratch directory
before launching the commands. The default workload uses 512 structures and
24 repetitions per mode. Compare the scientific output SHA-256 values in
the four `metrics.json` files. Compare workload CPU and peak RSS between
`off` and `reference`, and report export timing and bytes separately. Use
repeated groups with varied mode order when estimating overhead. In the
limited export, look for `MSM-ERR-ARG-001` in the retained counts with zero
event rows shown. In the slowdown, check the P95 increase for
`trajectory.rmsd` and the sample counts in both runs.

For unchanged history polling, start
`smonitor history "$runs" --reference reference --serve` in a separate
terminal. Use the printed URL as `history_url` and retain status, body size,
and wall time for each conditional request. The unchanged responses should
be 304 with an empty body. Stop the local server once the probe ends.

```bash
etag=$(curl -fsS -D - -o /dev/null "$history_url" |
    awk 'tolower($1) == "etag:" { sub(/\r$/, "", $2); print $2 }')
test -n "$etag"
for poll in {1..20}; do
    curl -fsS -H "If-None-Match: $etag" -o /dev/null \
        -w '%{http_code} %{size_download} %{time_total}\n' "$history_url"
done
```

## Sentinel adoption plan

The goal is to help users recover from common failures and give maintainers
enough evidence to verify the repair and catch its return. Use the editable
installations in `MolI_dev@3.14` for the following deliveries.

| Delivery | Evidence to close it |
| --- | --- |
| 0. Consolidate Sentinel | Capture the export fix, offline and live guidance, and JSON command in focused commits. Validate the candidate with the bundle, CLI, Sentinel, and documentation checks. Record the remaining integration scope separately. |
| 1. Guided notebook recovery | Start with MolSysMT's invalid distance cutoff and a repeatable optional-dependency case in a fresh JupyterLab kernel. Use library-owned guidance. A teammate follows the visible action and verifies the corrected result. Record time to the first useful action and to verified recovery, plus the diagnostic evidence for the selected attempt. |
| 2. Cross-library regression checks | Run representative MolSysSuite cases with Pytest Receptor and the diagnostic identity baseline. Demonstrate a clean run, a new diagnostic, and an incomplete capture as distinct outcomes. Keep the test result and the diagnostic comparison separately available. |
| 3. Profiling of a known regression | Compare the same workload with and without a controlled slowdown. Sentinel should locate the affected span against a saved reference and show P95 with sample counts. Check ordinary workload overhead with capture on and off, and verify that both runs produce the same scientific output. |
| 4. MolSys-AI recovery | Consume guidance during a real tool invocation and connect it to the failed attempt. The caller supplies the approved scientific parameter and authorizes the retry. Verify the corrected result independently and include a control with incomplete or redacted evidence. |

Deliveries 2 and 3 can use the same notebook evidence once there is a
reproducible workflow. Delivery 4 uses the provider-owned guidance and
verified retry from delivery 1. Keep capture explicit and selectors
redaction-aware. The established release qualification gates apply when
preparing public artifacts.

The local check for delivery 2 exercises the
[collective diagnostic baseline](collective_evidence_pack.md#cross-library-diagnostic-baseline).
It compares independent passing runs and rejects a new diagnostic identity
or a capture that dropped an extension, while preserving pytest's outcome.

### Profiling regression pilot

Delivery 3 exercised MolSysMT on 512 pentalanine structures in
`MolI_dev@3.14`. Five groups ran the same workflow in fresh processes with
profiling disabled, summary profiling enabled, and a controlled regression.
Each run recorded 24 repetitions. The regression repeated the RMSD calculation
twice within the same span. The RMSD and contact-map bytes agreed across all
15 runs.

The median per-run P95 of `trajectory.rmsd` rose from 27.3 to 84.2 ms, with
24 of 24 samples used in each profiled run. In the representative comparison,
the span was fifth by current P95 and first by increase from the reference.
Sentinel now offers both orders and keeps the sample counts visible.

A separate set of 30 alternating on/off pairs in one warmed process measured
a median increase of 3.9 ms of CPU per 512-structure analysis (1.55%). The
middle half of the paired differences ranged from -2.0 to 9.4 ms. These
measurements used timing summaries with timeline retention disabled.
Exporting one profiled summary bundle took 4.8 ms median wall time across
the five reference runs. The paired timing excludes export.

### MolSys-AI recovery pilot

Delivery 4 exercised `MolSysAIAgent` and `ToolExecutor` from the existing
`molsys-ai-server/client` prototype at `389f06e`. The local pilot registered
the MolSysMT contact map, used a fixed plan and `EchoModelClient`, and called
SMonitor's [Python guidance API](../docs/content/user/audit-cli.md#query-diagnostic-guidance-as-json)
inside the tool adapter. The application provided the approved `0.8 nm`
cutoff and checked the corrected contact map against an independently
calculated `8 angstroms` reference on 512 pentalanine structures.

The adapter assigned a correlation ID to each invocation. Its rich bundle
retained three failed attempts in the shared buffer. The new failed attempt
received one action, a control with the argument redacted received none,
and the successful retry held zero scoped diagnostic records. The unscoped
retry bundle could still match the earlier failures. The Python guidance
query took about 1 ms median over 30 reads of the same saved capture.
The separate `molsys-ai-agent` package still owns production adoption.

## Next development steps

The following notes record the delivery history that followed the
[2026-11-28 checkpoint](README.md#development-checkpoint-2026-11-28).
See [current work](#current-work) for open checks.

Project B's [first local HTML report](../docs/content/user/bundles-and-export.md#offline-html-reports)
is implemented. It shows retained and exported counts separately, groups coded
incidents, and orders exported rows by timestamp. A directory export can include
its separate event file through `--events`.

Project B's [local Sentinel viewer](../docs/content/user/bundles-and-export.md#compare-saved-runs-in-sentinel)
compares two rich bundles in a standalone HTML file. It supports incident
search and filtering, links to both run views, and shows recorded P95 timings.
The [local history index](../docs/content/user/bundles-and-export.md#index-saved-runs-in-sentinel)
links saved run folders to their reports and comparisons with a selected reference.
It filters runs by retained diagnostic code counts, including summary-only exports.
The profiling panel follows one function or span across runs and shows each
P95, change from the reference, and sample coverage.
Its [local browser mode](../docs/content/user/bundles-and-export.md#watch-saved-runs-locally)
refreshes the index as saved snapshots arrive. Unchanged polls use file metadata
and conditional responses. A MolSysSuite development pilot
used the dialanine demo and the MolSysMT contact map. An invalid cutoff produced
eight `MSM-ERR-ARG-001` events, and a corrected cutoff produced none. Both runs
recorded eight contact-call samples and two viewer samples for inspection.

In a live pilot, the same dialanine flow updated one run at three explicit
checkpoints. The browser retained its run link as the contact-call sample
count advanced to two and a captured error remained in the run's audit.
Two summary exports and the final bounded export took 6.6–9.0 ms each on
Linux/Python 3.14.10. A 30-request loopback probe of the three saved bundles
reduced combined client/server CPU time from 469 to 43 ms for unchanged polls.
The conditional responses had empty bodies.

A pentalanine trajectory pilot loaded 512 structures, aligned the backbone,
and computed backbone RMSD and C-alpha contacts. Three paired runs in
`MolI_dev@3.14` enabled profiling in both modes. The captured runs wrote two
summary checkpoints and a terminal bundle capped at 32 event rows. All six
successful runs produced identical output bytes. The median paired wall-time
increase was 21.9 ms, and peak process RSS was about 299 MiB in both modes.
Individual exports took 2.8–4.4 ms. A separate invalid-cutoff run retained
`MSM-ERR-ARG-001` in its terminal bundle.

The guided contact-map pilot repeated the 512-structure workload in
`MolI_dev@3.14`. It matched `MSM-ERR-ARG-001` with the recorded
`get_contacts` source, the `threshold` argument, and a time dimension before
showing the MolSysMT distance-cutoff guidance. An explicit `0.8 nm` cutoff
produced the same contact map as the `8 angstroms` reference in five repeated
pairs. The Sentinel comparison recorded one matching incident in the failed
capture and zero in the corrected capture. The pilot used a local rule and
an explicitly supplied cutoff. The median export took 4.4 ms across ten
captures. The median interpretation took 0.10 ms across five matches and
measures only the pilot rule. A human diagnosis time remains to be measured.

The offline renderer now accepts a local guidance file. The documented
MolSysMT rule tells the reader to use the distance cutoff from their analysis
protocol. In the repeated pilot, Sentinel linked to the rule under the
failed run. The corrected run and a control that redacted the argument
showed no rule. [Render guidance from a local rule file](../docs/content/user/bundles-and-export.md#add-diagnostic-guidance-to-a-report).

The same guidance file is available in offline and live histories. The live
server loads it at startup and matches rules for the requested run or
comparison. In a loopback probe with 96 entries copied from the same two
pilot captures, enabling guidance produced the same index and ETag. Thirty
conditional polls in each mode returned empty 304 responses. Median combined
client/server CPU time was 3.95 ms without guidance and 3.86 ms with it.

`smonitor guidance` exposes the same matches and redaction-aware evidence
coverage as JSON. A consumer pilot in `MolI_dev@3.14` selected the contact-map
rule from the failed capture, reran with a cutoff supplied by the protocol,
and verified the resulting array against the reference. All five attempts
matched the reference over 512 structures. The corrected captures had zero
matching diagnostics and the redacted control returned no guidance. The
median CLI invocation took 130 ms over ten calls including interpreter
startup. [JSON output and coverage](../docs/content/user/audit-cli.md#query-diagnostic-guidance-as-json).

The first rich export failed because the retained argument was a Pint
quantity. JSON bundle summaries and event rows now use the file handler's
text fallback for values without a native JSON representation. Redactions
are applied before serialization.

The viewer probe repeated the four pilot bundles to make histories of 4, 32,
and 96 runs. At 96 runs, reusing compact run summaries reduced median CPU time
for a single-file index update from 179 to 19 ms and the process peak RSS rise
from 32.7 to 5.5 MiB. The figures include the loopback client and server. A poll
with unchanged files took 3.6 ms median CPU and returned an empty body.

The [permanent collective test](collective_evidence_pack.md#permanent-pytest-receptor-check)
checks that Pytest Receptor records `ARG-ERR-VAL-001` for the invalid quantity
and that the corrected call succeeds.

The [Project C startup measurement](#pathlib-startup-review) found that moving
the runtime-only `pathlib` imports still loads the module during startup.
Full deferral moved the cost to configuration and broke runtime type
resolution. The measured result supports keeping the eager type imports.

Complete validation and release qualification use the exact candidate once
an Ixtlilton turn is available. The workflow-policy upgrade has its own
tracking issue. [MolI #69](https://git.uibcdf.org/MolI/MolI/issues/69) ·
[SMonitor #1](https://git.uibcdf.org/MolI/smonitor/issues/1)

## Historical roadmap through 0.11

The phases and dated checklists below record the original plans. Local
Sentinel reports and history have since shipped on the development branch.
Use [current work](#current-work) for decisions on the next candidate.

## Phase 0 — Scaffold
- Create package layout: `core/`, `emitters/`, `handlers/`, `config/`.
- Add empty `__init__.py` in each subpackage.
- Add a small `__version__` and `__all__` definition in the top-level package.
- Add `policy/` package for policy engine.
Status: **Done** (structure + package scaffold committed)

## Phase 1 — Core MVP
- Implement `core.context` with contextvars:
  - `push_frame(frame)`
  - `pop_frame()`
  - `get_context()`
- Implement `core.manager`:
  - singleton via module-level instance
  - `configure(...)`
  - `emit(event)`
  - `add_handler(handler)` / `remove_handler(handler)`
- Add profile support in manager (`profile`, `style`) with runtime override.
- Implement `core.decorator`:
  - `@signal` that wraps functions
  - ensures push/pop
  - on exception: emit error event and re-raise
Status: **Done** (core context, manager, @signal; args_summary flag added)

## Phase 2 — Emitters
- `emitters.warn`:
  - wrap `warnings.showwarning`
  - turn warnings into events
- `emitters.log`:
  - implement a `logging.Handler` that forwards logs
  - optionally `LoggerAdapter` with extra context
- `emitters.error`:
  - optional `sys.excepthook` integration
- Implement policy engine (routing/filtering/transforms) and integrate before handler dispatch.
- Add `_smonitor.py` discovery in `config.discovery`.
Status: **Done (initial)** (warnings/logging/exceptions emitters; policy engine core; discovery stub; logging captureWarnings integration)

## Phase 3 — Handlers
- `handlers.console`:
  - Rich output (optional dependency)
  - fallback plain formatting
- `handlers.file`:
  - text logs with timestamps
- `handlers.json`:
  - JSON lines for telemetry
- Ensure handlers honor active `profile` for formatting.
Status: **Done** (console/file/json implemented; rich handler optional; memory handler added)

## Phase 4 — Integration
- Add `@signal` to `arg_digest` and `dep_digest` entrypoints.
- Add `_smonitor.py` in MolSysMT root for hints and formatting.
- Replace MolSysMT logging setup with `smonitor.configure`.
- Update to `_smonitor.py` naming and profile-based output controls.
Status: **Done** (integration helpers + adoption across MolSysMT, ArgDigest, DepDigest, PyUnitWizard)

## Phase 5 — Docs & Examples
- Document the event model.
- Provide examples for warning interception and custom handlers.
- Add a cookbook for context chain visualization.
- Document `_smonitor.py` schema, policy engine, and communication styles by profile.
Status: **Done** (MyST docs migrated; role-based user routes, showcase scenarios, and standards-based adoption guides completed)

## Additional Hardening
- Add CLI for validation/reporting and profile selection.
- Add environment variable support.
Status: **Done** (CLI + env config added)

## Additional QA
- Add event schema validation in dev/qa profiles.
- Add optional strict SIGNALS enforcement.
Status: **Done**

## Plan to 0.10 (Stable)

**H1 — Ecosystem integration (minimum)** (Done)
- MolSysMT, ArgDigest, DepDigest, PyUnitWizard integrated.

**H2 — Emitter hardening**
- Prevent duplicate emissions (warnings/logging).
- Skip recursive delivery into active handlers and observers. **Done**

**H3 — Handler UX** (Done)
- Rich console formatting finalized for user/dev/qa (Exceptional visual style implemented).
- File/JSON outputs stabilized.
- Memory handler added.

**H4 — Documentation**
- User guide with real examples.
- Developer guide for CODES/SIGNALS.
- Troubleshooting section.

**H5 — Release**
- Versioning, conda build, docs publish.

## 0.10 Status
- Feature complete; hardening and docs polish remain before 0.10.0 finalization.

## 0.11 Plan (Pre-1.0 Stabilization)
- Align all docs (`README`, `SPEC`, `devguide`, Sphinx pages) with actual behavior.
- Validate release gates in clean environments:
  - `pytest`
  - docs build (`make -C docs html`)
  - package build and CLI smoke checks
- Freeze and document public API surface (and keep internals private-by-default).
- Add API contract tests for exported symbols and core behavior.
- Run integration smoke checks in ecosystem repositories.
Status: **Done** — this section describes the `0.11` window and is kept as history.

Progress checkpoint:
- docs/routes largely stabilized and aligned with runtime behavior,
- integrator guidance expanded (handlers, advanced integration API, AI-agent workflow),
- end-user rescue flow and adoption templates published.
- QA CI now includes package artifact build (`sdist`/`wheel`) and wheel install + CLI smoke checks.
- Agent-profile contract tests added for template resolution and machine-oriented handler payloads.
- shared collective E2E module added in `tests/e2e/test_collective_error_path.py` and validated locally.

## AI-Agent Readiness Plan (Integrator-Facing)

Done:
- `agent` profile documented and available in user docs.
- Bundles/events provide machine-readable inputs for triage pipelines.
- Standards include integration contract and end-user support artifacts.

Pending hardening before 1.0:
- Add deterministic triage examples keyed by stable contracts (`code` + context signature). **Done**
- Add redaction policy examples for bundle sharing in automated pipelines. **Done**
- Add a compact "agent-ready checklist" to release gates. **Done**

## Profiling (Developer Utility)
- Timeline buffer and sampling.
- Spans for manual blocks.
- Export to JSON/CSV.
Status: **Done**

## Historical telemetry and Sentinel proposal after 0.10
- Phase A: Local export bundles (privacy‑first). **Done**
- Phase B: Opt‑in telemetry client with rate limits.
- Phase C: Sentinel server + public dashboard.
- Phase D: LLM triage on aggregated reports.

## Next Concrete Steps
1. Add release-gate CI checks for package build/install smoke + docs build. **Done**
2. Add explicit public API contract tests (top-level exports + integrations API). **Done**
3. Add agent-profile payload contract tests and snapshot fixtures. **Done** —
   `tests/test_agent_payload_snapshot.py` with fixtures under `tests/snapshots/`.
   The field-by-field tests protect what somebody remembered to assert; the
   snapshot states that there are no other fields, which is what a frozen
   contract needs in both directions.
4. Add a short operational runbook in docs for weekly maintenance loops. **Done**

## Historical 0.11 checklist for 1.0.0

1. Stabilization window
- Duration: 2-4 weeks on top of `0.11.x`.
- Scope: bugfixes, hardening, tests/docs consistency only.
- Status: **Active** (started 2026-02-27).

2. Weekly control loop
- Check CI health for SMonitor and integrated ecosystem libraries.
- Review repeated warning/error codes and incident trends.
- Review support bundles for reproducibility quality.
- Latest snapshot (2026-03-04): CI green, pytest green, line coverage ~98%, branch-rate ~95%.
- CI stabilization gate: enforce branch-rate floor at 0.92 on the main CI workflow.

3. PR acceptance rules
- `pytest` passes.
- `make -C docs html` passes.
- QA CI smoke passes (`sdist`/`wheel` build + wheel install + CLI smoke).
- No breaking public API change unless explicitly approved for post-1.0.

4. Release-candidate freeze
- Freeze public export surface.
- Freeze semantics of published diagnostic codes/signals.
- Decide which instance attribute names the catalog base classes own
  (`code`, `message`, `raw_message`, `extra`, and whether `hint` returns):
  see `devguide/pending_proposals/hint_ownership_on_catalog_instances.md`.
  Consumers already assign some of these before `super().__init__()`.
- Update release notes with any contract-relevant change.

5. Exit criteria for 1.0.0
- No open high-severity defects in SMonitor.
- CI stable across supported matrix for a sustained period.
- Ecosystem smoke validations completed.

## 1.0.0 Adoption & Discovery Plan

1. Ecosystem visibility
- Add a visible “Diagnostics powered by SMonitor” section in sibling libraries:
  MolSysMT, MolSysViewer, ArgDigest, DepDigest, and PyUnitWizard.

2. Proof by examples
- Publish short “before vs after” examples showing clearer user guidance and
  improved developer diagnostics.

3. Fast onboarding
- Keep a “5-minute integration” path as the main entry point in docs.

4. Packaging discoverability
- Improve project metadata (PyPI/conda/readme keywords and summary) focused on
  diagnostics, warnings, telemetry, and scientific Python.

5. Communication
- Announce releases and integration outcomes in project channels
  (GitHub discussions + lab communication channels).

6. Default adoption in new projects
- Require `_smonitor.py` + catalog wiring in all new ecosystem packages.

7. Trust through stability
- Keep CI status, coverage trend, and release notes visible and updated.

8. Reusable integration kit
- Maintain and promote `standards/SMONITOR_GUIDE.md` and standards templates as
  the official copy/adapt toolkit for third-party adopters.

## Future: Project Metadata (Post‑0.10)
- Load `doc_url`, `issues_url`, `api_url` from `pyproject.toml` under `[tool.smonitor]`.
- Inject metadata into emitted events for consistent user hints.

## Future: smonitor ↔ smonitor-sentinel UX
- User opt‑in with clear consent.
- Local‑first bundles for manual sharing.
- Public health dashboard by library/version.
- Developer workflow: codes → docs → fixes.

## Future: AI Support & Repair (Post‑0.10)
- Structured outputs (CODES/SIGNALS, bundles) for agents.
- Triage + dedup pipelines based on `code` and `trace_hash`.
- Suggested fixes with human approval.

## Post-1.0 Roadmap (towards 2.0)

### Project A — Pytest/CI Diagnostic Integration

Goal:
- enrich test-failure triage in local runs and CI without replacing native pytest output.

Scope:
- pytest plugin/hooks to emit SMonitor events on failed tests;
- stable triage keys (`code` + context signature);
- terminal summary section for grouped failures and actionable hints;
- optional JUnit enrichment (`user_properties`) for CI tooling;
- bundle export on failed CI jobs for reproducible support/triage.

Constraints:
- low-noise defaults (emit on failures, not on passing tests);
- explicit redaction policy for exported diagnostics artifacts;
- maintain compatibility with current pytest workflows.

Target window:
- start after 1.0.0 stabilization;
- mature before 2.0.0 as the default CI triage path.

Implementation design (agreed baseline):

Objective:
- keep pytest as the primary failure source;
- add an SMonitor layer for reproducible CI triage with stable keys.

How it should work:
1. pytest runs normally and keeps its native report.
2. a pytest plugin/hook emits SMonitor events only for failures.
3. at end of run, export a bundle (`bundle.json` + `events.jsonl`).
4. CI uploads that bundle as an artifact.
5. automated/human triage groups incidents by `code` + context signature.

Per-failure event payload:
- `level`: `ERROR`
- `code`: for example `TEST-FAIL-ASSERT`, `TEST-FAIL-EXC`, `TEST-FAIL-TIMEOUT`
- `source`: `tests.path::test_name`
- `message`: short normalized failure summary
- `extra`:
  - `nodeid`
  - `exception_type`
  - `assert_excerpt` (truncated)
  - `phase` (`setup`/`call`/`teardown`)
  - `duration`
- `context`:
  - `python_version`
  - `platform`
  - `git_sha`
  - `workflow`/`job` (in CI)

Deterministic grouping key:
- compute hash from:
  - `code`
  - normalized `source`
  - `exception_type`
  - normalized first failure line
- result stored as stable `triage_key` across runs.

Pytest technical integration:
- primary hook: `pytest_runtest_makereport`
  - when `report.failed` in relevant phase, emit event.
- end hook: `pytest_sessionfinish`
  - emit aggregate summary (`passed`/`failed`/`skipped`, top codes).
- optional bootstrap fixture/session setup for `smonitor.configure(profile="qa")`.

Recommended configuration:
- activate only in CI or behind flag:
  - `SMONITOR_TEST_REPORT=1`
- profile policy:
  - `qa` in CI
  - optional `dev` locally
- event buffer baseline:
  - `event_buffer_size` around `1000`.

CI pipeline expectations:
1. run pytest with plugin enabled.
2. always export bundle at end (even when pytest fails).
3. apply default redaction policy:
  - `--redact extra.local_path`
  - `--redact extra.env`
  - `--drop-context` for sensitive environments.
4. upload diagnostics artifact.

Phasing:
- Phase 1 (MVP):
  - capture failed tests (`call.failed`) only
  - 2-3 failure codes
  - bundle export + CI artifact
  - no complex traceback parsing.
- Phase 2:
  - better failure classifier (`assert`, `import`, `dependency`, `timeout`)
  - stronger `triage_key`
  - automatic markdown summary for PR/checks.
- Phase 3:
  - cross-run diff (new vs recurrent incidents)
  - prioritization rules by severity/frequency.

Useful pytest output channels:
1. `pytest_runtest_logreport` + `terminalreporter`
  - print short per-failure SMonitor line (`code`, `hint`, `triage_key`, bundle path).
2. `pytest_terminal_summary`
  - append `SMonitor Triage Summary` with top codes, groups by `triage_key`, frequent hints.
3. test report metadata (`user_properties`)
  - store `smonitor_code`, `triage_key`, etc. for JUnit/CI consumers.

Output design recommendation:
- per-test output minimal (single extra line on failure);
- final summary rich in `terminal_summary`;
- verbosity controlled by `--smonitor-report=off|minimal|full` and profile policy.

### Project B — HTML Diagnostics Support

Goal:
- provide a user-facing, readable diagnostics report (local and CI artifacts).

Scope:
- static HTML report generated from bundles/events;
- sections for summary, grouped incidents, warnings/errors timeline, and actionable hints;
- links between stable codes/signals and contract-aware guidance;
- run-to-run comparison view (incremental phase).

Extension path:
- optional remote web service (sentinel-style) for team-level aggregation and support workflows, opt-in and privacy-first.

Constraints:
- local-first operation must remain fully functional offline;
- remote mode must enforce redaction, access control, and retention policy.

Target window:
- advance the first static report during stabilization while complete
  Ixtlilton validation is deferred;
- optional hosted aggregation considered on the path to 2.0.0.

Implementation design (agreed baseline):

Phase 1 — Immediate static local HTML (no server):
- render a standalone HTML file from an existing diagnostics bundle.
- minimum report content:
  - warning and error totals, retained events, and exported event rows;
  - incidents table with available codes, sources, hints and fingerprints;
  - recurrence grouping;
  - chronological event rows with the fields available in the bundle.
- usage model:
  - local: open file directly;
  - CI: upload as artifact.

Phase 2 — Navigable report with short history:
- Generate a local comparison page for two explicitly selected snapshots.
- Search retained incident groups, inspect both runs, and review their P95 timings.
- Index per-run snapshots stored under `reports/<timestamp>/`.
- Locate retained diagnostic codes across saved runs and show matching counts.
- Follow a function or span across saved runs with P95, reference deltas, and sample counts.
- Watch the saved-run index on loopback and retain stable run links as snapshots arrive.
- Revalidate unchanged snapshots through file metadata and update a run from explicit checkpoints.

Phase 3 — Optional remote web service (sentinel-style):
- Prepare local exchange snapshots with explicit diagnostic and profiling selections.
- Receive validated snapshots in a local history with one latest revision per run.
- Exercise independent reader and writer access on loopback and an explicit history visibility window.
- Scope writes by producer and make on-disk cleanup explicit with retained revision floors.
- Submit selected workflow checkpoints through an explicit loopback client.
- backend ingests bundles (opt-in only).
- Filter the local team history by code, recorded SMonitor version, and environment.
- include guided diagnostics interpretation and remediation playbooks.
- enforce privacy requirements:
  - redaction,
  - retention rules,
  - access control.

Architecture decision:
- local-first by default (always exportable and useful offline).
- remote server remains an optional layer for teams needing centralization.

MVP command-line target:
- `smonitor render bundle.json --out report.html`
- same data source for local and CI workflows.
- keep implementation lightweight (simple template + minimal JavaScript, no heavy frontend stack).

### Project C — Import-cost reduction of the core module graph

Goal:
- lower what every dependent library pays to reach SMonitor, beyond the version
  lookup already corrected pre-1.0.

Baseline (medians of 21 runs, wheel installed into a clean venv, 2026-08-15):
- before the version-lookup fix: 67.3 ms;
- after it: 43.1 ms;
- remainder is the core module graph, dominated by `smonitor.core.manager`
  (~18 ms) pulling `pathlib` (~12.7 ms) and `dataclasses` → `inspect`.

Scope:
- defer `pathlib` in `core.manager`, which needs it only for
  `configure(config_path=...)`;
- review whether `dataclasses` and `re` must be imported at module scope;
- keep a subprocess regression guard per deferred module, in the spirit of
  `test_importing_smonitor_does_not_pull_in_importlib_metadata`.

Constraints:
- moving imports can change import order and cycles. Verify each slice with
  a fresh interpreter and the affected public contract checks.
- no public symbol may become lazily resolved: deferring `smonitor.bundle`
  behind a module-level `__getattr__` was measured (worth 1.6 ms) and rejected
  on those grounds.

Target window:
- Advance locally measured slices during stabilization while complete
  Ixtlilton validation is deferred.

#### First startup slice

Hashing and UUID helpers load when first used. Platform inspection loads when
collecting a rich bundle. The subprocess guard checks the eager public exports
and the first use of all three paths.

Across 13 fresh Python 3.14.10 interpreters per revision, median import CPU
fell from 59.1 to 54.0 ms. The measurement uses warmed bytecode and a fixture
for the build-generated version module. Import through first emission took
59.3 ms before and 58.5 ms after. The first rich bundle took 0.65 ms before
and 2.37 ms after.

#### Pathlib startup review

The current graph reaches `pathlib` through ten direct imports. Moving the
three runtime-only imports in the package initializer and file and JSON
handlers makes `integrations.core` the first importer. Its `Path` binding
also serves `BoundProvider` and the provider APIs.

The measurements are medians of 21 fresh interpreters per variant in
`MolI_dev@3.14` with Python 3.14.10. Each variant used a temporary copy of the
same source, precompiled bytecode, a fixture for the generated version module
and a minimal `_smonitor.py`. Invocations used `-S -B` and rotated variant
order. The CPU times are cumulative from immediately before `import smonitor`
through the named operation.

| Variant | Import (ms) | Through first emission (ms) | Through configuration (ms) |
| --- | ---: | ---: | ---: |
| Current | 49.43 | 54.07 | 68.52 |
| Runtime-only imports moved | 49.26 | 53.96 | 68.41 |
| All direct imports moved | 44.48 | 49.36 | 68.61 |

The three-import variant left `pathlib` loaded at import time and resolved
all eleven inspected path-bearing interfaces with `typing.get_type_hints`.
The full-deferral probe omitted `pathlib` at import time and saved 4.95 ms
there. Configuring the application consumed that saving. All eleven hint
checks failed with an unresolved `Path`, including checks for
`export_bundle`, `compare_bundles`, `BoundProvider`, and `register_provider`.
Keep those annotations resolvable when evaluating future startup changes.

## Futurist Backlog (Agent-First + Scientific Libraries)

The following 25 ideas are recorded for strategic planning beyond current
stabilization work.

### A. Advanced diagnostics and ecosystem foresight (10)

1. `Contract Drift Radar`
- detect behavior drift by diagnostics patterns across versions/environments.

2. `Repro Packs Deterministic`
- export minimal, reproducible run packs (env + seed + synthetic inputs).

3. `Diagnostics Policy-as-Code`
- versioned, testable, auditable policy profiles per context (CI/user/HPC).

4. `Semantic Incident Fingerprints`
- robust grouping resilient to message/stack textual variability.

5. `Auto-Playbooks by Code`
- standardized remediation flows per diagnostic code.

6. `Dependency Early-Warning`
- correlate incident spikes with dependency/version changes.

7. `Experiment Observability Bridge`
- diagnostics tied to scientific workflow units (notebooks/pipelines/runs).

8. `Human+Agent Co-Debug Protocol`
- explicit collaboration trace for agent proposals and human decisions.

9. `Privacy Grades`
- formal export classes (`internal`, `external`, `public`) with verifiable redaction.

10. `Dynamic Quality Gates`
- release gates adapting to incident risk signals and recurrence trends.

### B. Agent-native automation and autonomy roadmap (15)

11. `Agent Intent Channel`
- runtime intent declaration (`explore`, `optimize`, `repair`) to tune diagnostics.

12. `Machine-Action Hints`
- structured action directives (`try_command`, `rerun_test`, `open_doc`, `edit_file`).

13. `Fix Verification Contracts`
- mandatory evidence checks before accepting automated patches.

14. `Agent Memory Bridge`
- privacy-aware short/medium-term memory of incidents, fixes, and outcomes.

15. `Counterfactual Diagnostics`
- expected-outcome modeling for candidate fixes ("if X, then Y should clear").

16. `Cost-Aware Triage`
- optimization by CI/runtime cost, regression risk, and user impact.

17. `Multi-Agent Coordination Protocol`
- role-separated triage/patch/review handoff with explicit contracts.

18. `Confidence Scoring`
- confidence + evidence scoring for each diagnosis and suggested action.

19. `Synthetic Failure Injection`
- contract-driven failure generation to train and validate repair agents.

20. `Autonomous Canary Mode`
- pre-release autonomous scenario runs with regression thresholds.

21. `Doc Sync Guardian`
- automatic doc-contract drift detection and update enforcement.

22. `Runtime Negotiation API`
- capability negotiation between library and agent (strictness/privacy/profiling).

23. `Trust Ledger`
- historical quality ledger of agent proposals and human acceptance outcomes.

24. `Incident Graph`
- causal graph linking codes/signals/dependencies for root-cause prioritization.

25. `Policy Sandbox for Agents`
- safe simulation environment for agent diagnostic strategies before real execution.

## Execution Plan (Proposed)

Objective:
- move from ideas to validated impact with a focused subset of high-leverage initiatives.

Selected bets (first wave):
1. `Machine-Action Hints`
2. `Fix Verification Contracts`
3. `Semantic Incident Fingerprints`
4. `Doc Sync Guardian`
5. `Autonomous Canary Mode` (scoped MVP)

### Phase A — Foundation (post-1.0.0, short term)

Scope:
- define machine-action hint schema and contract versioning;
- define verification contract schema for automated fixes;
- define incident fingerprint v1 algorithm and stability constraints.

Deliverables:
- schema docs + examples;
- initial API/contracts in SMonitor;
- baseline tests for payload compatibility.

Success criteria:
- contracts are stable and test-covered;
- no regression in current user/developer diagnostics UX.

### Phase B — CI and Workflow Integration

Scope:
- integrate hints + verification contracts into pytest/CI diagnostics flow;
- add doc drift checks tied to diagnostics contract changes;
- expose fingerprint grouping in CLI/report outputs.

Deliverables:
- CI-ready triage summaries using stable fingerprints;
- PR/release checks for documentation drift;
- actionable hint output in machine-readable form.

Success criteria:
- reduced triage time for repeated incidents;
- reduced false-positive grouping noise across runs;
- documentation drift caught before merge.

### Phase C — Controlled Autonomy

Scope:
- introduce Autonomous Canary Mode for pre-release scenarios only;
- enforce verification contracts before any patch recommendation is considered valid;
- require explicit human approval for merge/release decisions.

Deliverables:
- canary scenario runner with thresholds;
- evidence-driven pass/fail gates;
- audit trace for agent suggestion -> verification -> human decision.

Success criteria:
- earlier detection of release regressions;
- measurable reduction of failed release candidates;
- zero unverified autonomous changes merged.

### Phase D — Adoption and Hardening (towards 2.0)

Scope:
- roll out selected capabilities across integrated ecosystem libraries;
- collect quality metrics and tune policies by context (CI, local dev, support);
- finalize 2.0 readiness based on operational evidence.

Deliverables:
- integration playbooks per library;
- dashboard/summary metrics for triage and verification quality;
- hardening pass on privacy/redaction defaults.

Success criteria:
- repeated-incident handling becomes deterministic and faster;
- agent suggestions show stable acceptance quality;
- maintainers report lower support/triage burden.

## Operating Rules for This Plan

1. Keep local-first behavior as default; remote/centralized features remain opt-in.
2. Preserve human ownership of merge/release decisions.
3. Version every machine-facing contract and test compatibility continuously.
4. Ship thin vertical slices; avoid large speculative implementations.

## Milestones
- M1: Core MVP and a single console handler.
- M2: Warnings + logging emitters.
- M3: JSON/file handlers + integration hooks.
- M4: Documentation and polished UX.

## 1.0.x Diagnostic Operability Addendum
- Add structured `extra_factory` support to `@signal` for low-friction QA/developer context on profiled calls. **Implemented**
- Surface `tags` in timeline exports and add `timings_by_tag` to `report()`. **Implemented**
- Evaluate slow-call threshold events as an opt-in pre-1.0/1.0.x feature. **Implemented (opt-in core support added)**


## 1.0.x Slow-signal event checkpoint

The profiling layer now supports opt-in slow-signal events via `slow_signal_ms` and `slow_signal_level`.

- Slow-signal events are disabled by default.
- When enabled, `@signal` measures call duration even if sampling-based profiling is disabled.
- Calls crossing the threshold emit `SMONITOR-SIGNAL-SLOW` with structured payload including duration, threshold, tags, and user-supplied `extra_factory` context.
- This is intended for developer and QA workflows rather than default user-facing output.

## 1.0.x Human-readable payload truncation checkpoint

Human-readable handlers now apply profile-aware truncation to large structured payload fragments.

- `console` and `file` handlers truncate oversized structured values for `qa`, `dev`, and `debug` profiles.
- Machine-oriented payloads remain unchanged in the routed event and JSON handler output.
- The goal is to keep QA and developer output actionable without flooding terminals or log lines.

## Immediate next implementation slices (checkpoint)

The current recommended execution order for the next sessions is:

1. Add optional coalescing for repeated transient warnings.
   - Goal: reduce retry noise while preserving total attempt count and final failure reason.
   - Expected output: opt-in policy/config support and regression tests.

2. Reassess machine-oriented output normalization after the coalescing slice lands.
   - Goal: decide whether explicit normalized fields are needed for cross-library QA automation.
   - Expected output: either a minimal normalized machine payload contract or an explicit decision to keep current JSON/event structure unchanged.

This order is the active checkpoint for the next development sessions unless a higher-priority regression appears.


## 1.0.x Structured context helper checkpoint

SMonitor now exposes `integrations.context_extra(...)` for common structured diagnostic fields (`caller`, `form`, `requested_attribute`, `resource`, `provider`, `operation`).

- The helper is intended to reduce repeated local payload assembly across MolSysSuite libraries.
- Additional helper expansion should remain conservative and keyword-only to preserve payload stability.


## 1.0.x Bundle/report triage summary checkpoint

SMonitor now exposes triage-oriented summaries in `report()` and bundle exports.

- `report()` includes counts by event code and category.
- `report()` includes a compact `slow_signals_recent` list for the most recent slow-signal events.
- `collect_bundle()` mirrors those fields under `triage` so QA can inspect summarized artifacts without reading raw event streams first.


## 1.0.x Warning coalescing checkpoint

SMonitor now supports opt-in coalescing of repeated transient warnings via `warning_coalesce_window_s`.

- The first warning in a coalescing window is emitted normally.
- Repeated matching warnings inside the window are suppressed from handlers and event buffering.
- Suppressed duplicates are tracked in `report()["coalesced_warnings"]` and mirrored in bundle triage output.
- Finalized coalescing windows also emit `SMONITOR-WARNING-COALESCED` summary events so CI/event streams keep the aggregate retry outcome.


## 1.0.x Machine-output normalization checkpoint

SMonitor now exposes a normalized machine-oriented payload in JSON handler output.

- The `normalized` section contains stable core fields and selected structured-context keys.
- Canonical retry/causal keys are now reserved in `context_extra(...)` and promoted into `normalized` output for cross-library QA ingestion.
- This is intended to simplify cross-library QA ingestion without changing the underlying event schema.
- Further normalization should remain incremental and backward compatible.


## Pre-1.0 Diagnostic Operability Completion Plan

Goal:
- turn SMonitor into a clearly superior diagnostic/triage layer before `1.0.0`;
- make repeated incidents easier to group, compare, prioritize, and hand off;
- reduce log noise without losing decision-grade information;
- keep all additions backward compatible and local-first by default.

Constraint:
- no public contract breakage in existing event fields;
- additions should be additive, opt-in where appropriate, and covered by API/contract tests.

### Slice 1 — Stable incident fingerprints [implemented]

Scope:
- add a deterministic `fingerprint` field for emitted events and normalized payloads;
- base it on stable contracts only:
  - `code`
  - `source`
  - `exception_type`
  - selected normalized extra fields
- expose fingerprint counts in `report()` and bundle triage.

Deliverables:
- fingerprint helper in core;
- `fingerprint` in routed event / JSON normalized payload;
- `events_by_fingerprint` in `report()` and bundle `triage`;
- tests for determinism and grouping behavior.

Success criteria:
- repeated incidents can be grouped without custom downstream logic;
- fingerprint stays stable across runs for semantically identical incidents.

### Slice 2 — Run/session/correlation identifiers [implemented]

Scope:
- add canonical identifiers for reproducibility:
  - `run_id`
  - `session_id`
  - `correlation_id`
- allow explicit injection and safe defaults;
- preserve local-first behavior.

Deliverables:
- manager/session-level identifiers;
- event propagation for correlation metadata;
- bundle metadata including run/session identifiers;
- tests covering explicit IDs and default generation.

Success criteria:
- QA can reconstruct which events belong to the same run/session/operation;
- bundles become easier to compare and hand off.

### Slice 3 — Incident classification and decision metadata [implemented]

Scope:
- add additive machine-oriented fields for decision support:
  - `incident_kind`
  - `severity`
  - `priority`
  - `diagnostic_confidence`
  - `recommended_action`
  - `next_step`
  - `retryable`
  - `support_needed`
- keep existing `level` semantics unchanged.

Deliverables:
- canonical helper support (`context_extra(...)` or equivalent additive path);
- normalized JSON promotion of those fields;
- contract tests for stable serialization.

Success criteria:
- users and agents can distinguish “what happened” from “what to do next”;
- triage can prioritize incidents without parsing prose hints.

### Slice 4 — Evidence-first payload structure [implemented]

Scope:
- add canonical `evidence` support for compact observed/expected/resource facts;
- define a conservative shape suitable for support and CI triage.

Deliverables:
- event payload convention for `evidence`;
- normalized JSON inclusion;
- docs/tests/examples showing minimal and rich evidence payloads.

Success criteria:
- support bundles capture decision-grade evidence without ad hoc key sprawl;
- handlers can present short evidence summaries without losing raw structure.

### Slice 5 — Stronger noise-reduction policies [implemented]

Scope:
- generalize beyond current warning coalescing toward policy-driven duplicate handling;
- support additive policies such as:
  - `emit_first`
  - `emit_last`
  - `emit_summary`
  - `emit_every_n`
- keep the current warning coalescing behavior backward compatible.

Deliverables:
- policy/config design for duplicate handling;
- summary-event strategy compatible with bundles and reports;
- regression tests for high-noise retry loops.

Success criteria:
- noisy workflows remain readable;
- aggregate information remains preserved and machine-usable.

### Slice 6 — Operational report improvements [implemented]

Scope:
- make `report()` immediately useful as an action surface;
- add:
  - top codes
  - top sources
  - top fingerprints
  - most noisy resources
  - most expensive tags/sources
  - blocking/actionable/recurrent summaries

Deliverables:
- additive `report()` sections;
- mirrored bundle triage sections;
- tests for ranking and summary determinism.

Success criteria:
- a maintainer can decide what to inspect first without scanning raw events;
- agents can consume ranked incident summaries directly.

### Slice 7 — Bundle comparison workflow [implemented]

Scope:
- add a first local diff workflow for support and CI:
  - compare two bundles
  - show new/disappeared/recurrent fingerprints
  - show count deltas and slow-signal deltas

Deliverables:
- initial local comparison API/CLI surface;
- Markdown/text summary suitable for issue/PR comments;
- tests for stable diff semantics.

Success criteria:
- repeated regressions become visible immediately;
- support handoff can answer “what changed?” reproducibly.

### Slice 8 — Human/agent dual-output hardening [implemented]

Scope:
- keep profile-based behavior, but harden the explicit separation between:
  - human-facing concise summaries
  - agent-facing machine payloads
- evaluate whether to expose a stable `human_summary` block without changing core event semantics.

Deliverables:
- docs + tests for dual-output expectations;
- optional additive summary field if needed.

Success criteria:
- handlers stay readable for humans while JSON/bundles stay deterministic for agents.

## Recommended execution order before 1.0.0

1. Stable incident fingerprints
2. Run/session/correlation identifiers
3. Incident classification and decision metadata
4. Evidence-first payload structure
5. Operational report improvements
6. Stronger noise-reduction policies
7. Bundle comparison workflow
8. Human/agent dual-output hardening

Status on 2026-03-10:
- slices 1-8 are implemented and covered by targeted tests;
- docs, standards, and Sphinx user docs have been refreshed for the new dual human/agent contract;
- remaining pre-`1.0.0` work is validation in real CI/support workflows, not new operability scope.
- full local operational validation was rerun after the slice-8 landing and is green:
  - `ruff check .`
  - `PYTHONPATH=. pytest -q`
  - `PYTHONPATH=. pytest -q --cov-config=.coveragerc --cov=smonitor --cov-report=term --cov-report=xml`

Future design note:
- `smonitor/integrations/core.py` currently acts as a contract kernel for canonical structured payloads.
- its branch count is acceptable as long as those branches keep encoding explicit contract rules rather than ad hoc behavior.
- after `1.0.0`, revisit internal decomposition only if real maintenance pain appears; until then, prefer small changes, contract tests, and synchronized docs for every semantic change.

Reasoning:
- slices 1-4 define the machine contract;
- slices 5-7 define the operator workflow;
- slice 8 consolidates UX without destabilizing the contract layer early.

## Revised 1.0.0 exit criteria

`1.0.0` should not be cut until all conditions below are true:

1. core/test/CI stability criteria remain satisfied;
2. existing public contracts remain backward compatible;
3. slices 1-6 are implemented and covered by tests;
4. at least an initial bundle comparison workflow exists;
5. at least one cross-library diagnostic workflow validates the new operability model end to end.
   **Done (2026-09-08)** — `devguide/operability_evidence_2026-09-08.md`, reproducible with
   `devtools/operability_evidence.py`. It exercised fingerprints, runtime identifiers, triage
   summaries, bundle comparison and dual output against ArgDigest's real suite, and produced
   two findings no test had: a fingerprint is only meaningful for a coded event
   (`uibcdf/smonitor#11`), and bundle comparison identified a broken integration from its
   signature alone — 234 events, none coded, sixteen at ERROR — with no traceback read.

Operational closure checklist for the stabilization window:

1. `main` remains clean and internally consistent.
   - no relevant pending core changes;
   - `README`, `docs`, `devguide`, and `standards` stay synchronized.
2. full local validation remains green.
   - `ruff check .`
   - `PYTHONPATH=. pytest -q`
   - `PYTHONPATH=. pytest -q --cov-config=.coveragerc --cov=smonitor --cov-report=term --cov-report=xml`
3. remote CI remains green in a sustained way.
   - multiple consecutive successful runs on primary workflows;
   - no new flakiness in the main gates.
4. no open high-severity SMonitor bugs remain.
   - nothing breaking public contracts, bundles, profiles, CLI, or support/triage flows.
5. operability is confirmed in at least one real CI/support workflow. **Done (2026-09-08)**;
   see `operability_evidence_2026-09-08.md`.
   - fingerprints, runtime identifiers, triage summaries, bundle comparison, and dual human/agent output are all exercised.
6. no further pre-`1.0.0` API changes are clearly required.
   - no missing canonical fields;
   - no public signatures needing redesign before freeze.
7. a short observation period passes without structural friction.

## Future Scope: Real-Time Performance Telemetry
- **Aggregated Performance Metrics**: Support for high-frequency analytical engines (e.g., HeavyAnalysisEngine).
- **Live Dashboard Protocol**: Event-driven real-time updates for throughput, memory pressure, and ETA.
