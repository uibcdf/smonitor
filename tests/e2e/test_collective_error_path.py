from __future__ import annotations

import importlib
import json
import os
import sys
from contextlib import contextmanager
from importlib.metadata import entry_points
from pathlib import Path

import pytest

pytest_plugins = ["pytester"]

REPO_ROOT = Path(__file__).resolve().parents[2]
SIBLING_PYW = REPO_ROOT.parent / "pyunitwizard"
SIBLING_ARG = REPO_ROOT.parent / "argdigest"
SIBLING_DEP = REPO_ROOT.parent / "depdigest"
SIBLING_SMON = REPO_ROOT.parent / "smonitor"
INVALID_QUANTITY_CODE = "ARG-ERR-VAL-001"
INVALID_QUANTITY_CORRELATION = "unit-pilot-invalid"
UNEXPECTED_TYPE_CODE = "ARG-ERR-TYPE-001"


#: CI sets this so a missing sibling is a failure rather than a silent skip. The
#: criterion this test answers for — a cross-library workflow validated end to end
#: — was being read as satisfied while the test skipped itself on every run.
REQUIRED = os.environ.get("SMONITOR_REQUIRE_COLLECTIVE_E2E") == "1"


def _require_siblings():
    missing = [
        str(path)
        for path in [SIBLING_PYW, SIBLING_ARG, SIBLING_DEP, SIBLING_SMON]
        if not path.exists()
    ]
    if missing:
        if REQUIRED:
            pytest.fail(
                "SMONITOR_REQUIRE_COLLECTIVE_E2E=1, but these are missing: " + ", ".join(missing)
            )
        pytest.skip("Sibling repos are not available in this environment")


@contextmanager
def _prepend_paths(paths: list[Path]):
    original = list(sys.path)
    try:
        for path in reversed(paths):
            sys.path.insert(0, str(path))
        yield
    finally:
        sys.path[:] = original


@contextmanager
def _force_fresh_imports(packages: list[str]):
    removed = {}
    before_keys = set(sys.modules)
    try:
        for package in packages:
            for key in list(sys.modules):
                if key == package or key.startswith(f"{package}."):
                    removed[key] = sys.modules.pop(key)
        yield
    finally:
        # Drop modules loaded during the context for tracked packages.
        for package in packages:
            for key in list(sys.modules):
                if (key == package or key.startswith(f"{package}.")) and key not in before_keys:
                    sys.modules.pop(key, None)
        sys.modules.update(removed)


def test_collective_error_path_emits_contract_signal_and_dependency_hints(tmp_path, capsys):
    _exercise_collective_error_path(tmp_path, capsys, fresh_smonitor=True)


def _exercise_collective_error_path(tmp_path, capsys, *, fresh_smonitor):
    _require_siblings()
    paths = [SIBLING_PYW, SIBLING_ARG, SIBLING_DEP, SIBLING_SMON]
    packages = ["pyunitwizard", "argdigest", "depdigest"]
    if fresh_smonitor:
        packages.append("smonitor")
    with _prepend_paths(paths), _force_fresh_imports(packages):
        puw = importlib.import_module("pyunitwizard")
        argdigest = importlib.import_module("argdigest")
        depdigest = importlib.import_module("depdigest")
        smonitor = importlib.import_module("smonitor")
        puw_support = importlib.import_module("argdigest.contrib.pyunitwizard_support")

        console = importlib.import_module("smonitor.handlers.console").ConsoleHandler()
        json_handler = importlib.import_module("smonitor.handlers.json").JsonHandler
        agent_path = tmp_path / "diagnostics.jsonl"
        manager = smonitor.configure(
            profile="user",
            level="WARNING",
            handlers=[console, json_handler(str(agent_path))],
            event_buffer_size=400,
            enabled=True,
            capture_logging=False,
            capture_warnings=False,
        )

        puw.configure.reset()
        puw.configure.load_library(["pint"])
        puw.configure.set_default_form("pint")
        puw.configure.set_default_parser("pint")

        @argdigest.arg_digest.map(
            distance={
                "kind": "quantity",
                "rules": [puw_support.check(dimensionality={"[L]": 1})],
            }
        )
        def _accept_distance(distance):
            return distance

        wrong_distance = puw.quantity(1.0, "picosecond", form="pint")
        corrected_distance = puw.quantity(1.0, "nanometer", form="pint")
        capsys.readouterr()

        with smonitor.diagnostic_scope(
            smonitor.CapturePolicy(),
            safe_extra={
                "correlation_id": INVALID_QUANTITY_CORRELATION,
                "pilot_marker": "synthetic-support-marker",
            },
        ):
            with pytest.raises(argdigest.DigestValueError) as caught:
                _accept_distance(wrong_distance)

        diagnostic_code = caught.value.code
        assert diagnostic_code == INVALID_QUANTITY_CODE
        user_output = capsys.readouterr().err
        assert "distance" in user_output and "[L]" in user_output
        assert caught.value.hint and caught.value.hint in user_output
        assert any(
            event["code"] == diagnostic_code
            and event["correlation_id"] == INVALID_QUANTITY_CORRELATION
            and event["extra"]["pilot_marker"] == "synthetic-support-marker"
            for event in manager.recent_events()
        )

        support_path = smonitor.export_identity_bundle(
            tmp_path / "support-identities.json", allowed_codes={diagnostic_code}
        )
        support_text = support_path.read_text(encoding="utf-8")
        assert "synthetic-support-marker" not in support_text
        support_bundle = json.loads(support_text)

        start = len(manager.recent_events())
        with smonitor.diagnostic_scope(
            smonitor.CapturePolicy(), safe_extra={"correlation_id": "unit-pilot-corrected"}
        ):
            assert _accept_distance(corrected_distance) is corrected_distance
        assert all(event["code"] != diagnostic_code for event in manager.recent_events()[start:])

        agent_records = [
            json.loads(line)["normalized"]
            for line in agent_path.read_text(encoding="utf-8").splitlines()
        ]
        failures = [record for record in agent_records if record["code"] == diagnostic_code]
        assert failures
        assert all(record["correlation_id"] == INVALID_QUANTITY_CORRELATION for record in failures)
        assert any(
            event["code"] == diagnostic_code and event["fingerprint"] == failures[0]["fingerprint"]
            for event in support_bundle["events"]
        )

        payload = depdigest.get_info("pyunitwizard", format="dict")
        dependencies = payload.get("dependencies", [])
        pint_rows = [item for item in dependencies if item.get("library") == "pint"]
        assert pint_rows
        assert "install" in pint_rows[0]


def test_collective_error_path_is_recorded_in_receptor_artifact(pytester, monkeypatch):
    _require_siblings()
    if not REQUIRED:
        pytest.importorskip("pytest_receptor")
    from pytest_receptor import read_artifact

    # Keep the SMonitor instance to which the child session attached its observer.
    pytester.makeini("[pytest]")
    child = pytester.makepyfile(
        test_collective_receptor="""
        import pytest

        from test_collective_error_path import _exercise_collective_error_path

        def test_error_and_correction(tmp_path, capsys):
            _exercise_collective_error_path(tmp_path, capsys, fresh_smonitor=False)

        @pytest.mark.parametrize("case", range(160))
        def test_fill_evidence_budget(case):
            pass

        def test_unexpected_type_diagnostic():
            from argdigest import DigestTypeError, arg_digest

            @arg_digest.map(count={"kind": "std", "rules": ["is_int"]})
            def accept_count(count):
                return count

            with pytest.raises(DigestTypeError) as caught:
                accept_count("not an integer")
            assert caught.value.code == "ARG-ERR-TYPE-001"
        """
    )
    paths = [str(Path(__file__).resolve().parent), str(REPO_ROOT)]
    if pythonpath := os.environ.get("PYTHONPATH"):
        paths.append(pythonpath)
    monkeypatch.setenv("PYTHONPATH", os.pathsep.join(paths))
    args = [
        "--receptor=llm",
        "-o",
        "receptor_rerun_command=python -m pytest",
    ]
    if not entry_points(group="pytest11", name="smonitor"):
        args[:0] = ["-p", "smonitor.pytest_plugin"]

    def capture(name, *selection):
        path = pytester.path / f"{name}.jsonl"
        result = pytester.runpytest_subprocess(*args, f"--receptor-events={path}", *selection)
        assert result.ret == pytest.ExitCode.OK
        return path

    def audit(command, path, *options, expected_status):
        result = pytester.run(sys.executable, "-B", "-m", "smonitor.cli", command, path, *options)
        assert result.ret == expected_status
        policy = json.loads(result.stdout.str())
        assert policy["pytest_outcome"] == "PASS"
        return policy

    accepted_test = f"{child.name}::test_error_and_correction"
    new_test = f"{child.name}::test_unexpected_type_diagnostic"
    reference_path = capture("accepted", accepted_test)
    baseline = pytester.path / "baseline.json"
    policy = audit("pytest-baseline", reference_path, "--out", baseline, expected_status=0)
    (reference_identity,) = policy["identities"]
    assert policy["ok"] and reference_identity["code"] == INVALID_QUANTITY_CODE
    check_options = [
        "--baseline",
        baseline,
        "--require-diagnostics",
        "--provider-root",
        SIBLING_ARG / "argdigest",
        "--provider-root",
        SIBLING_DEP / "depdigest",
        "--provider-root",
        SIBLING_PYW / "pyunitwizard",
    ]
    clean_path = capture("clean", accepted_test)
    clean = audit("pytest-check", clean_path, *check_options, expected_status=0)
    assert clean["ok"] and clean["new_identities"] == clean["disappeared_identities"] == []

    failures = [
        event.data
        for event in read_artifact(clean_path).events
        if event.type == "extension"
        and event.data["namespace"] == "uibcdf.smonitor@1"
        and event.data["payload"]["code"] == INVALID_QUANTITY_CODE
    ]
    assert failures
    assert {
        (record["nodeid"], record["phase"], record["payload"]["correlation_id"])
        for record in failures
    } == {
        (
            accepted_test,
            "call",
            INVALID_QUANTITY_CORRELATION,
        )
    }

    changed_path = capture("changed", accepted_test, new_test)
    changed = audit("pytest-check", changed_path, *check_options, expected_status=1)
    (new_identity,) = changed["new_identities"]
    assert new_identity["code"] == UNEXPECTED_TYPE_CODE
    assert changed["violations"] == [{"rule": "new_diagnostic_identity", "identity": new_identity}]
    assert changed["disappeared_identities"] == []

    # Place the new type diagnostic after the cap has removed later phase detail.
    capped_path = capture(
        "capped",
        "--receptor-events-max-bytes=65536",
        accepted_test,
        f"{child.name}::test_fill_evidence_budget",
        new_test,
    )
    capped_artifact = read_artifact(capped_path)
    assert capped_artifact.complete and capped_artifact.integrity_valid
    assert capped_artifact.final.data["counts"]["passed"] == 162
    assert capped_artifact.final.data["artifact_policy"]["truncated"]
    assert capped_artifact.final.data["extensions"]["dropped"] == 1
    capped = audit("pytest-check", capped_path, *check_options, expected_status=1)
    assert not capped["ok"] and capped["new_identities"] == []
    assert {entry["rule"] for entry in capped["violations"]} == {
        "artifact_truncated",
        "extensions_incomplete",
        "extensions_dropped",
    }
