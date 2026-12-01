"""Capture and verify an OpenMM recovery in a local Sentinel history."""

from __future__ import annotations

import argparse
import json
import subprocess
import sys
from math import isclose
from pathlib import Path
from unittest.mock import patch

_BACKEND = "openmm.unit"
_CODE = "DEP-ERR-MISS-001"
_CALLER = "pyunitwizard.configure.load_library"
_INSTALL_COMMANDS = ("pip install openmm", "conda install -c conda-forge openmm")


def _simulate_missing_backend(puw, checker):
    find_spec = checker.find_spec
    checker.is_installed.cache_clear()
    try:
        with patch.object(
            checker, "find_spec", lambda name: None if name == _BACKEND else find_spec(name)
        ):
            try:
                puw.configure.load_library(_BACKEND)
            except ModuleNotFoundError as error:
                if _BACKEND not in str(error):
                    raise
                return
    finally:
        checker.is_installed.cache_clear()

    raise RuntimeError("PyUnitWizard loaded OpenMM while discovery was hidden")


def _capture(destination, attempt):
    import pyunitwizard as puw
    from depdigest.core import checker

    import smonitor
    from smonitor.handlers.console import ConsoleHandler

    if not checker.is_installed(_BACKEND):
        raise RuntimeError("The pilot needs OpenMM installed to verify a real retry")

    manager = smonitor.get_manager()
    manager.configure(
        profile="user",
        level="ERROR",
        handlers=[ConsoleHandler()],
        capture_logging=False,
        capture_warnings=False,
        capture_exceptions=False,
        event_buffer_size=8,
        args_summary=False,
        profiling=False,
        enabled=attempt == "failed",
        correlation_id=attempt,
    )
    # Each subprocess starts with a fresh buffer. Only capture the retry in
    # the recovery subprocess so its snapshot excludes the preceding failure.
    _simulate_missing_backend(puw, checker)
    run = destination / "runs" / attempt
    if attempt == "recovered":
        manager.configure(enabled=True)
        puw.configure.load_library(_BACKEND)
        from openmm import unit

        quantity = puw.quantity(1.0, unit.nanometer, form=_BACKEND)
        result = puw.get_value(quantity, to_unit=unit.angstrom)
        if not isclose(result, 10.0, rel_tol=0, abs_tol=1e-12):
            raise RuntimeError(f"Expected 10 Å from the OpenMM retry, got {result}")
        _write_json(run / "conversion.json", {"nanometers": 1.0, "angstroms": float(result)})

    smonitor.export_bundle(run / "bundle.json", drop_context=True, max_events=8, atomic=True)
    if attempt == "failed":
        smonitor.export_bundle(
            destination / "runs" / "incomplete" / "bundle.json",
            drop_context=True,
            include_events=False,
            atomic=True,
        )


def _write_json(path, payload):
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(payload, indent=2) + "\n", encoding="utf-8")


def _read_json(path):
    return json.loads(path.read_bytes())


def _verify_bundles(runs):
    from smonitor import compare_bundles

    failed = runs / "failed" / "bundle.json"
    recovered = runs / "recovered" / "bundle.json"

    events = _read_json(failed)["events"]
    if len(events) != 1 or events[0]["code"] != _CODE:
        raise RuntimeError(f"Expected one {_CODE} from PyUnitWizard's backend gate")
    event = events[0]
    extra = event["extra"]
    hint = extra.get("hint", "")
    if (
        event["correlation_id"] != "failed"
        or extra.get("library") != "openmm"
        or extra.get("caller") != _CALLER
        or not all(command in hint for command in _INSTALL_COMMANDS)
    ):
        raise RuntimeError("The OpenMM event lacks the backend, caller or installation evidence")

    comparison = compare_bundles(recovered, failed)
    delta = comparison["code_delta"].get(_CODE)
    if delta != {"before": 1, "after": 0, "delta": -1} or _read_json(recovered)["events"]:
        raise RuntimeError("The retry did not capture a clean diagnostic comparison")

    incomplete = _read_json(runs / "incomplete" / "bundle.json")
    count = incomplete["triage"]["events_by_code"].get(_CODE)
    if incomplete["events"] or count != 1:
        raise RuntimeError("The incomplete capture must retain one incident and no event rows")
    conversion = _read_json(runs / "recovered" / "conversion.json")
    return {
        "failed": {"code": _CODE, "caller": extra["caller"], "count": delta["before"]},
        "recovered": {"code": _CODE, "count": delta["after"], "conversion": conversion},
        "incomplete": {
            "status": "insufficient_evidence",
            "retained_count": count,
            "exported_event_rows": len(incomplete["events"]),
            "missing": ["exported_event_rows", "verified_conversion"],
        },
    }


def _find_page(directory, pattern, subtitle):
    for path in sorted(directory.glob(pattern)):
        page = path.read_text(encoding="utf-8")
        if f"<p>{subtitle}</p></header>" in page:
            return path.name, page
    raise RuntimeError(f"Sentinel did not render {subtitle!r}")


def _verify_history(directory):
    failed, failure = _find_page(directory, "run-*.html", "failed")
    recovered, comparison = _find_page(
        directory, "compare-*.html", "recovered compared with failed"
    )
    incomplete, summary = _find_page(directory, "run-*.html", "incomplete")
    if _CODE not in failure or not all(command in failure for command in _INSTALL_COMMANDS):
        raise RuntimeError("The Sentinel run page lacks the OpenMM diagnostic or its commands")
    previous_only = f'<td>Previous only</td><td><code class="identity">{_CODE}</code></td>'
    if previous_only not in comparison:
        raise RuntimeError("Sentinel did not show the OpenMM incident as previous only")
    if _CODE not in summary or "No exported event rows available." not in summary:
        raise RuntimeError("Sentinel did not distinguish the incomplete timeline")
    return {"failed": failed, "recovered": recovered, "incomplete": incomplete}


def run_pilot(destination):
    destination.mkdir(parents=True)
    for attempt in ("failed", "recovered"):
        subprocess.run(
            [sys.executable, "-B", __file__, str(destination), "--capture", attempt], check=True
        )
    evidence = _verify_bundles(destination / "runs")
    subprocess.run(
        [
            sys.executable,
            "-B",
            "-m",
            "smonitor.cli",
            "history",
            str(destination / "runs"),
            "--reference",
            "failed",
            "--out",
            str(destination / "sentinel"),
        ],
        check=True,
    )
    evidence["sentinel_pages"] = _verify_history(destination / "sentinel")
    _write_json(destination / "verification.json", evidence)
    print(f"{_CODE}: 1 -> 0. OpenMM retry: 1 nm = 10 Å.")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("destination", type=Path, help="New directory for the recovery evidence")
    parser.add_argument("--capture", choices=("failed", "recovered"), help=argparse.SUPPRESS)
    args = parser.parse_args()
    destination = args.destination.resolve()
    if args.capture:
        _capture(destination, args.capture)
    else:
        run_pilot(destination)


if __name__ == "__main__":
    main()
