from __future__ import annotations

import importlib
import json
import os
import sys
from contextlib import contextmanager
from pathlib import Path

import pytest

REPO_ROOT = Path(__file__).resolve().parents[2]
SIBLING_PYW = REPO_ROOT.parent / "pyunitwizard"
SIBLING_ARG = REPO_ROOT.parent / "argdigest"
SIBLING_DEP = REPO_ROOT.parent / "depdigest"
SIBLING_SMON = REPO_ROOT.parent / "smonitor"


#: CI sets this so a missing sibling is a failure rather than a silent skip. The
#: criterion this test answers for — a cross-library workflow validated end to end
#: — was being read as satisfied while the test skipped itself on every run.
REQUIRED = os.environ.get("SMONITOR_REQUIRE_COLLECTIVE_E2E") == "1"


def _missing_siblings() -> list[str]:
    return [
        str(path)
        for path in [SIBLING_PYW, SIBLING_ARG, SIBLING_DEP, SIBLING_SMON]
        if not path.exists()
    ]


def _siblings_available() -> bool:
    return not _missing_siblings()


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


@pytest.mark.skipif(
    not _siblings_available() and not REQUIRED,
    reason="Sibling repos are not available in this environment",
)
def test_collective_error_path_emits_contract_signal_and_dependency_hints(tmp_path, capsys):
    if not _siblings_available():
        pytest.fail(
            "SMONITOR_REQUIRE_COLLECTIVE_E2E=1, but these are missing: "
            + ", ".join(_missing_siblings())
        )
    paths = [SIBLING_PYW, SIBLING_ARG, SIBLING_DEP, SIBLING_SMON]
    packages = ["pyunitwizard", "argdigest", "depdigest", "smonitor"]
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
                "correlation_id": "unit-pilot-invalid",
                "pilot_marker": "synthetic-support-marker",
            },
        ):
            with pytest.raises(argdigest.DigestValueError) as caught:
                _accept_distance(wrong_distance)

        diagnostic_code = caught.value.code
        assert diagnostic_code == "ARG-ERR-VAL-001"
        user_output = capsys.readouterr().err
        assert "distance" in user_output and "[L]" in user_output
        assert caught.value.hint and caught.value.hint in user_output
        assert any(
            event["code"] == diagnostic_code
            and event["correlation_id"] == "unit-pilot-invalid"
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
        assert all(record["correlation_id"] == "unit-pilot-invalid" for record in failures)
        assert any(
            event["code"] == diagnostic_code and event["fingerprint"] == failures[0]["fingerprint"]
            for event in support_bundle["events"]
        )

        payload = depdigest.get_info("pyunitwizard", format="dict")
        dependencies = payload.get("dependencies", [])
        pint_rows = [item for item in dependencies if item.get("library") == "pint"]
        assert pint_rows
        assert "install" in pint_rows[0]
