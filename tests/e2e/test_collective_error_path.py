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
MISSING_DEPENDENCY_CODE = "DEP-ERR-MISS-001"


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


def _capture_profile(smonitor, directory, profile):
    json_handler = importlib.import_module("smonitor.handlers.json").JsonHandler
    path = directory / "diagnostics.jsonl"
    handlers = [json_handler(str(path))]
    if profile == "user":
        console = importlib.import_module("smonitor.handlers.console").ConsoleHandler
        handlers.insert(0, console())
    manager = smonitor.configure(
        profile=profile,
        level="WARNING",
        handlers=handlers,
        event_buffer_size=400,
        enabled=True,
        capture_logging=False,
        capture_warnings=False,
    )
    return manager, path


def _diagnostic_attempt(path, code, correlation_id, *, profile):
    records = [json.loads(line) for line in path.read_text(encoding="utf-8").splitlines()]
    (record,) = [
        record
        for record in records
        if record["code"] == code and record["correlation_id"] == correlation_id
    ]
    normalized = record["normalized"]
    assert record["profile"] == profile
    assert normalized["code"] == code
    assert normalized["correlation_id"] == correlation_id
    assert normalized["fingerprint"]
    return record


def _profile_identity(record):
    normalized = record["normalized"]
    return tuple(normalized[key] for key in ("code", "source", "fingerprint"))


def test_collective_error_path_emits_contract_signal_and_dependency_hints(tmp_path, capsys):
    user = _exercise_collective_error_path(tmp_path / "user", capsys, fresh_smonitor=True)
    agent = _exercise_collective_error_path(
        tmp_path / "agent", capsys, fresh_smonitor=True, profile="agent"
    )
    assert _profile_identity(user) == _profile_identity(agent)


def _exercise_collective_error_path(tmp_path, capsys, *, fresh_smonitor, profile="user"):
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

        manager, diagnostics_path = _capture_profile(smonitor, tmp_path, profile)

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

        # This exception is observed at the throwing signal. Approve its
        # emission-only label explicitly, without copying the exception text.
        approved_source = "argdigest.core.registry.run"
        with (
            smonitor.observe_diagnostics(
                operation_id=INVALID_QUANTITY_CORRELATION,
                providers=["argdigest"],
                sources=[approved_source],
            ) as failing_attempt,
            smonitor.diagnostic_scope(
                smonitor.CapturePolicy(),
                safe_extra={
                    "correlation_id": INVALID_QUANTITY_CORRELATION,
                    "pilot_marker": "synthetic-support-marker",
                },
            ),
        ):
            with pytest.raises(argdigest.DigestValueError) as caught:
                _accept_distance(wrong_distance)

        diagnostic_code = caught.value.code
        assert diagnostic_code == INVALID_QUANTITY_CODE
        receipt = failing_attempt.snapshot()
        assert receipt["operation_id"] == INVALID_QUANTITY_CORRELATION
        assert receipt["coverage"] == "complete"
        assert receipt["events"] == [
            {"code": diagnostic_code, "source": approved_source, "level": "ERROR"}
        ]
        assert "synthetic-support-marker" not in json.dumps(receipt)
        console_output = capsys.readouterr().err
        if profile == "user":
            assert "distance" in console_output and "[L]" in console_output
            assert caught.value.hint and caught.value.hint in console_output
        else:
            assert not console_output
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
        with (
            smonitor.observe_diagnostics(
                operation_id="unit-pilot-corrected", providers=["argdigest"]
            ) as corrected_attempt,
            smonitor.diagnostic_scope(
                smonitor.CapturePolicy(), safe_extra={"correlation_id": "unit-pilot-corrected"}
            ),
        ):
            assert _accept_distance(corrected_distance) is corrected_distance
        assert corrected_attempt.snapshot()["coverage"] == "complete"
        assert corrected_attempt.snapshot()["events"] == []
        assert all(event["code"] != diagnostic_code for event in manager.recent_events()[start:])

        record = _diagnostic_attempt(
            diagnostics_path, diagnostic_code, INVALID_QUANTITY_CORRELATION, profile=profile
        )
        assert record["source"] == approved_source
        assert record["extra"]["argname"] == "distance"
        assert record["normalized"]["caller"].endswith("_accept_distance")
        assert any(
            event["code"] == diagnostic_code
            and event["fingerprint"] == record["normalized"]["fingerprint"]
            for event in support_bundle["events"]
        )

        payload = depdigest.get_info("pyunitwizard", format="dict")
        dependencies = payload.get("dependencies", [])
        pint_rows = [item for item in dependencies if item.get("library") == "pint"]
        assert pint_rows
        assert "install" in pint_rows[0]
        return record


def test_optional_dependency_reports_install_actions_and_retries(tmp_path, capsys, monkeypatch):
    _require_siblings()
    paths = [SIBLING_PYW, SIBLING_DEP, SIBLING_ARG, SIBLING_SMON]
    with (
        _prepend_paths(paths),
        _force_fresh_imports(["pyunitwizard", "depdigest", "argdigest", "smonitor"]),
    ):
        puw = importlib.import_module("pyunitwizard")
        depdigest = importlib.import_module("depdigest")
        checker = importlib.import_module("depdigest.core.checker")
        smonitor = importlib.import_module("smonitor")

        puw.configure.reset()
        puw.configure.load_library("pint")
        puw.configure.set_default_parser("pint")

        @depdigest.dep_digest("pint")
        def convert_distance():
            length = puw.quantity(1.0, "nanometer", form="pint")
            return puw.get_value(length, to_unit="angstrom")

        config = depdigest.DepConfig(
            libraries={"pint": {"type": "soft", "pypi": "Pint", "conda": "pint"}}
        )
        find_spec = checker.find_spec

        def find_without_pint(name):
            return None if name == "pint" else find_spec(name)

        records = []
        with depdigest.temporary_package_config(__name__, config):
            for profile in ("user", "agent"):
                manager, path = _capture_profile(smonitor, tmp_path / profile, profile)
                capsys.readouterr()
                correlation_id = f"backend-missing-{profile}"
                with monkeypatch.context() as missing:
                    missing.setattr(checker, "find_spec", find_without_pint)
                    checker.is_installed.cache_clear()
                    try:
                        with smonitor.diagnostic_scope(
                            smonitor.CapturePolicy(), safe_extra={"correlation_id": correlation_id}
                        ):
                            with pytest.raises(ImportError, match="pip install Pint"):
                                convert_distance()
                    finally:
                        checker.is_installed.cache_clear()

                console_output = capsys.readouterr().err
                if profile == "user":
                    assert "Required library 'Pint' not found." in console_output
                    assert "pip install Pint" in console_output
                    assert "conda install -c conda-forge pint" in console_output
                else:
                    assert not console_output

                record = _diagnostic_attempt(
                    path, MISSING_DEPENDENCY_CODE, correlation_id, profile=profile
                )
                assert record["source"] == "depdigest.error.missing_dependency"
                assert record["extra"]["library"] == "Pint"
                assert record["normalized"]["caller"] == "convert_distance"
                assert "pip install Pint" in record["normalized"]["hint"]
                records.append(record)

                before_retry = len(manager.recent_events())
                with smonitor.diagnostic_scope(
                    smonitor.CapturePolicy(),
                    safe_extra={"correlation_id": f"backend-ready-{profile}"},
                ):
                    assert convert_distance() == pytest.approx(10.0)
                assert all(
                    event["code"] != MISSING_DEPENDENCY_CODE
                    for event in manager.recent_events()[before_retry:]
                )

        assert _profile_identity(records[0]) == _profile_identity(records[1])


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
