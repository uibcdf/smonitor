# Devtools

This folder provides conda environment definitions and a conda-build recipe.

## Create conda environments

Development:

```bash
conda env create -f devtools/conda-envs/development_env.yaml -n smonitor-dev
```

Tests:

```bash
conda env create -f devtools/conda-envs/test_env.yaml -n smonitor-test
```

QA:

```bash
conda env create -f devtools/conda-envs/qa_env.yaml -n smonitor-qa
```

Docs:

```bash
conda env create -f devtools/conda-envs/docs_env.yaml -n smonitor-docs
```

Build:

```bash
conda env create -f devtools/conda-envs/build_env.yaml -n smonitor-build
```

## Build the conda package locally

Use the build environment for packaging:
The `meta.yaml` uses `GIT_DESCRIBE_TAG` for the version. Ensure your git tags are set or
export the variable before building.


## Maintained distribution inputs

`python devtools/check_distribution_inputs.py --suite-root /path/to/pinned/molsyssuite`
reviews the committed 15-route inventory, source resource paths and actual public
Python bounds. The provider checkout must match the inventory's full commit with
unmodified tools. Runtime requirements come from `pyproject.toml`; optional pytest
bridge/collective source checks do not create required public dependencies.

With `--candidate-sha FULL_SHA --output RECEIPT`, bootstrap reviews declarations
and requires executed exact-source full-matrix/policy jobs; this is separate from
installed-file qualification. Workflow changes need renewed manual review before
updating their inventory hashes. The publisher and promoter retain their local
version/file/public guards. Original public 0.18.0 and 0.19.0 evidence remains unchanged;
future releases need their own installed and public qualification.

Owning review: uibcdf/smonitor#35. Durable guard: tests/test_distribution_inputs.py.

## Manual Linux validation on Ixtlilton

Use a confirmed Ixtlilton turn for the complete suite and artifact builds.
Record the candidate, workload, estimated duration and agreed stop time in
the site coordination issue. The lab procedure defines admission, host
headroom and the limits for the whole process family. [Interim validation policy](https://git.uibcdf.org/MolI/MolI/src/branch/main/devguide/policies/interim_linux_validation_and_conda.md) ·
[Site procedure](https://git.uibcdf.org/MolI/MolI-Infraestructura/src/branch/main/operations/ixtlilton-local-ci.md#interim-manual-work-on-ixtlilton) ·
[Turn coordination](https://git.uibcdf.org/MolI/MolI-Infraestructura/issues/1)

### Prepare the exact source

Activate `MolI_dev@3.14`. Set `source_workspace` to the directory holding the
`smonitor`, `argdigest`, `depdigest`, `pyunitwizard` and `MolSysSuite` clones.
Set `candidate_sha`, `argdigest_sha`, `depdigest_sha` and `pyunitwizard_sha`
to the reviewed full commit hashes. Set `scratch_parent` to an existing
directory on `/fast_data` outside any Git checkout. Keeping pytest's temporary
directory outside the source tree keeps pytester subprocesses from inheriting
the source project's root in their diagnostic test IDs.

```bash
set -euo pipefail
validation_python="${CONDA_PREFIX:?Activate MolI_dev@3.14}/bin/python"
"$validation_python" -B -c 'import sys; assert sys.version_info[:2] == (3, 14)'
validation_root="$(mktemp -d "${scratch_parent:?Set the scratch parent}/smonitor-validation-XXXXXXXX")"
if git -C "$validation_root" rev-parse --git-dir >/dev/null 2>&1; then
    printf 'Choose a scratch parent outside all Git checkouts.\n' >&2
    exit 1
fi

snapshot_checkout() {
    git clone --quiet --no-checkout "$1" "$2"
    git -C "$2" switch --quiet --detach "$3"
    test "$(git -C "$2" rev-parse HEAD)" = "$3"
}

snapshot_checkout "$source_workspace/smonitor" "$validation_root/smonitor" "$candidate_sha"
snapshot_checkout "$source_workspace/argdigest" "$validation_root/argdigest" "$argdigest_sha"
snapshot_checkout "$source_workspace/depdigest" "$validation_root/depdigest" "$depdigest_sha"
snapshot_checkout "$source_workspace/pyunitwizard" "$validation_root/pyunitwizard" "$pyunitwizard_sha"
sdk_sha="$("$validation_python" -B -c 'import sys, tomllib; print(tomllib.load(open(sys.argv[1], "rb"))["shared_tool"]["commit"])' \
    "$validation_root/smonitor/devtools/dependency_routes.toml")"
snapshot_checkout "$source_workspace/MolSysSuite" "$validation_root/dependency-sdk" "$sdk_sha"
```

For a policy-caller change, also run `check_repository.py` from the exact
MolSysSuite policy tag selected in `.github/workflows/molsyssuite-policy.yml`.
Pass the candidate checkout, `--repository uibcdf/smonitor` and
`--skip-guide-content` as the shared workflow does. Record the selected tag's
source SHA and the check outcome. The current central guide check runs
separately through `check_component_guide.py`. [MolSysSuite adoption lifecycle](https://git.uibcdf.org/MolI/MolSysSuite/src/branch/main/devguide/adoption_lifecycle.md)

### Run the checks and retain evidence

Save this driver as `$validation_root/validate.sh`. Its exit status records
the result of the checks, including the coverage floor. The strict-schema
check and artifact checks can still deliver evidence after a pytest failure.

```bash
#!/usr/bin/env bash
set -euo pipefail
validation_root=$1
candidate_sha=$2
validation_python=$3
validation_ruff="${validation_python%/*}/ruff"
cd "$validation_root/smonitor"
test "$(git rev-parse HEAD)" = "$candidate_sha"
test -z "$(git status --porcelain)"
mkdir -p "$validation_root/tmp" "$validation_root/reports"
reports="$validation_root/reports"
export PYTHONPATH="$PWD" PYTHONDONTWRITEBYTECODE=1 TMPDIR="$validation_root/tmp"
export SMONITOR_REQUIRE_COLLECTIVE_E2E=1
export OPENBLAS_NUM_THREADS=1 OMP_NUM_THREADS=1 MKL_NUM_THREADS=1 RAYON_NUM_THREADS=1

{
    printf 'Candidate %s on %s\n' "$candidate_sha" "$(uname -m)"
    "$validation_python" --version
    "$validation_ruff" --version
    for provider in argdigest depdigest pyunitwizard dependency-sdk; do
        printf '%s %s\n' "$provider" "$(git -C "$validation_root/$provider" rev-parse HEAD)"
    done
} | tee "$reports/inputs.log"

"$validation_python" -B devtools/check_distribution_inputs.py \
    --suite-root "$validation_root/dependency-sdk" --output "$reports/dependency-inputs.json"
"$validation_ruff" check --force-exclude .
"$validation_ruff" format --check --force-exclude .

validation_status=0
"$validation_python" -m pytest --receptor=llm -o 'receptor_rerun_command=python -m pytest' \
    --basetemp "$validation_root/tmp/pytest" --junitxml "$reports/pytest.xml" \
    --receptor-events "$reports/pytest.jsonl" --cov-config=.coveragerc \
    --cov=smonitor --cov-report="xml:$reports/coverage.xml" \
    2>&1 | tee "$reports/pytest.log" || validation_status=1
"$validation_python" - "$reports/coverage.xml" <<'PY' || validation_status=1
import sys
import xml.etree.ElementTree as ET

branch_rate = float(ET.parse(sys.argv[1]).getroot().attrib["branch-rate"])
print(f"Branch coverage: {branch_rate:.2%} (required: 92%)")
raise SystemExit(int(branch_rate < 0.92))
PY
SMONITOR_PROFILE=qa SMONITOR_STRICT_SCHEMA=1 "$validation_python" -m pytest \
    --receptor=llm -o 'receptor_rerun_command=python -m pytest' \
    tests/test_schema_strict.py tests/test_validation.py \
    2>&1 | tee "$reports/schema-tests.log" || validation_status=1

if "$validation_python" -m build --no-isolation --outdir "$validation_root/dist" \
    > "$reports/build.log" 2>&1; then
    "$validation_python" devtools/check_license_artifacts.py --dist-dir "$validation_root/dist" \
        > "$reports/license.json" || validation_status=1
    if "$validation_python" -m pip install --no-index --no-deps --no-compile --no-cache-dir \
        --target "$validation_root/installed" "$validation_root"/dist/smonitor-*.whl \
        > "$reports/install.log" 2>&1; then
        (
            cd "$validation_root"
            export PYTHONPATH="$validation_root/installed"
            "$validation_python" -c 'from pathlib import Path; import smonitor; assert Path(smonitor.__file__).resolve().is_relative_to(Path("installed").resolve()); print(smonitor.__version__)' &&
            "$validation_python" -m smonitor.cli --check --check-event '{"level":"WARNING","message":"ok"}'
        ) 2>&1 | tee "$reports/installed-smoke.log" || validation_status=1
    else
        validation_status=1
    fi
else
    validation_status=1
fi

"$validation_python" docs/_gen_catalog.py
SPHINXWORKING=True "$validation_python" -m sphinx -b html -j 1 -W docs "$validation_root/html" \
    > "$reports/sphinx.log" 2>&1
exit "$validation_status"
```

Launch the driver during the confirmed turn. Set `turn_seconds` to the
remaining approved runtime, allowing time for the unit to stop before the
agreed deadline. The example uses the measured SMonitor budget from the
`38724ea` run. Apply the site operator's approved limits for the current turn.

```bash
set -euo pipefail
validation_unit="smonitor-validation-$(basename "$validation_root")"
systemd-run --user --wait --collect --pipe --unit="$validation_unit" \
    --working-directory="$validation_root/smonitor" \
    --property=CPUQuota=100% --property=MemoryHigh=1G --property=MemoryMax=2G \
    --property=MemorySwapMax=0 --property=TasksMax=128 \
    --property="RuntimeMaxSec=${turn_seconds:?Set the remaining approved runtime}" \
    --property=TimeoutStopSec=4s --property=KillMode=control-group \
    -- /usr/bin/bash "$validation_root/validate.sh" "$validation_root" \
    "$candidate_sha" "$validation_python" 2>&1 | tee "$validation_root/unit.log"
```

After the unit and its process family exit, release the turn in the site
coordination issue. Record the exact commit, sibling and SDK commits, command,
environment, resource usage and outcomes in the owning SMonitor issue or
pull request. Use `unit.log`, the reports directory and the artifact hashes in
`license.json` to check the record. Keep detailed test artifacts in the
private work directory and report blocked, interrupted and failed checks
with their actual disposition. [Example validation record](https://git.uibcdf.org/MolI/smonitor/issues/1#issuecomment-12613) ·
[Example turn release](https://git.uibcdf.org/MolI/MolI-Infraestructura/issues/1#issuecomment-12610)

## Integration and operability probes

`python devtools/verify_integration.py --help` describes the source integration
sweep. Its existing catalog loader isolates its temporary module namespace and
restores prior caller module identities on success, diagnosed error and
interruption. It does not import the scientific package root.

`python devtools/operability_evidence.py COMPONENT --out REPORT.json` executes
that component's configured `tests` selection and retains diagnostic evidence.
Use it only for an explicitly authorized suite; a resource review does not
request execution of deferred scientific tests. Optional `--compare-with BASELINE`
compares the retained report. The CLI returns the pytest status, or comparison
status after a passing suite; a useful bundle after failure is not a passing
check. The existing explicit output overwrite remains the operator's choice.
The tool does not delete requested reports, baseline inputs or caller work.

See `devguide/resource_lifecycle_review.md`, uibcdf/smonitor#43/#44 and
uibcdf/molsyssuite#104 for bounded evidence and historical cleanup limitations.
