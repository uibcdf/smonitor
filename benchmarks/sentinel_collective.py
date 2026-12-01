"""Exercise scientific, diagnostic and profiling outcomes in one workflow."""

from __future__ import annotations

import argparse
import json
import os
import subprocess
import sys
from importlib.util import find_spec
from pathlib import Path
from time import sleep

_WORKLOAD = "collective-distance-conversion-v1"
_SPAN = "collective.distance_conversion"
_CASES = {
    "reference": (0, 0),
    "repeat": (0, 0),
    "diagnostic": (1, 0),
    "slowdown": (0, 1),
    "short": (0, 3),
}


def test_collective_capture():
    import pytest
    import pyunitwizard as puw
    from argdigest import DigestTypeError, DigestValueError, arg_digest
    from argdigest.contrib.pyunitwizard_support import check

    import smonitor
    from smonitor.profiling import span

    case = os.environ["SMONITOR_PILOT_CASE"]
    destination = Path(os.environ["SMONITOR_PILOT_OUTPUT"])
    smonitor.configure(
        profile="qa",
        handlers=[],
        event_buffer_size=32,
        profiling=True,
        profiling_sample_rate=1.0,
        profiling_buffer_size=0,
        profiling_hooks=[lambda: {"workload_id": _WORKLOAD}],
    )
    puw.configure.load_library(["pint"])
    puw.configure.set_default_form("pint")
    puw.configure.set_default_parser("pint")

    @arg_digest.map(distance={"kind": "quantity", "rules": [check(dimensionality={"[L]": 1})]})
    def convert_distance(distance):
        return float(puw.get_value(distance, to_unit="angstrom"))

    @arg_digest.map(count={"kind": "std", "rules": ["is_int"]})
    def accept_count(count):
        return count

    distance = puw.quantity(1.0, "nanometer", form="pint")
    assert convert_distance(distance) == pytest.approx(10.0)
    with pytest.raises(DigestValueError) as invalid:
        convert_distance(puw.quantity(1.0, "picosecond", form="pint"))
    assert invalid.value.code == "ARG-ERR-VAL-001"
    if case == "diagnostic":
        with pytest.raises(DigestTypeError) as unexpected:
            accept_count("not an integer")
        assert unexpected.value.code == "ARG-ERR-TYPE-001"

    for _ in range(2 if case == "short" else 24):
        with span(_SPAN):
            value = convert_distance(distance)
            if case == "slowdown":
                sleep(0.02)
        assert value == pytest.approx(10.0)
    smonitor.export_bundle(destination / "bundle.json", include_events=False, drop_extra=True)
    (destination / "scientific.json").write_text(json.dumps({"distance_angstrom": value}) + "\n")


def _cli(destination, name, *args, expected):
    result = subprocess.run(
        [sys.executable, "-B", "-m", "smonitor.cli", *map(str, args)],
        stdout=subprocess.PIPE,
        check=False,
    )
    (destination / f"{name}.json").write_bytes(result.stdout)
    if result.returncode != expected:
        raise RuntimeError(
            f"{destination.name}/{name}: expected {expected}, got {result.returncode}"
        )
    return json.loads(result.stdout)


def run_pilot(destination):
    providers = []
    for package in ("argdigest", "depdigest", "pyunitwizard"):
        spec = find_spec(package)
        if spec is None or spec.origin is None:
            raise RuntimeError(f"Missing pilot provider {package}")
        providers.extend(("--provider-root", Path(spec.origin).resolve().parent))
    destination.mkdir(parents=True)
    policy = destination / "profiling-policy.json"
    policy.write_text(
        json.dumps(
            {
                "schema": "smonitor.profiling-policy@1",
                "workload_id": _WORKLOAD,
                "checks": [{"name": _SPAN, "max_p95_increase_ms": 10, "min_samples": 20}],
            },
            indent=2,
        )
        + "\n",
        encoding="utf-8",
    )
    baseline = destination / "diagnostic-baseline.json"
    reference = destination / "reference"

    for case, (diagnostic_exit, profiling_exit) in _CASES.items():
        run = destination / case
        run.mkdir()
        artifact = run / "events.jsonl"
        subprocess.run(
            [
                sys.executable,
                "-B",
                "-m",
                "pytest",
                "--receptor=llm",
                "-p",
                "no:cacheprovider",
                "-o",
                "receptor_rerun_command=python -m pytest",
                f"--receptor-events={artifact}",
                f"{Path(__file__).resolve()}::test_collective_capture",
            ],
            env={**os.environ, "SMONITOR_PILOT_CASE": case, "SMONITOR_PILOT_OUTPUT": str(run)},
            check=True,
        )
        if case == "reference":
            _cli(run, "baseline", "pytest-baseline", artifact, "--out", baseline, expected=0)
        diagnostics = _cli(
            run,
            "diagnostics",
            "pytest-check",
            artifact,
            "--baseline",
            baseline,
            "--require-diagnostics",
            *providers,
            expected=diagnostic_exit,
        )
        profiling = _cli(
            run,
            "profiling",
            "compare",
            run / "bundle.json",
            reference / "bundle.json",
            "--profiling-policy",
            policy,
            expected=profiling_exit,
        )
        if (run / "scientific.json").read_bytes() != (reference / "scientific.json").read_bytes():
            raise RuntimeError(f"{case}: scientific result differs from the reference")
        if case == "diagnostic" and [item["code"] for item in diagnostics["new_identities"]] != [
            "ARG-ERR-TYPE-001"
        ]:
            raise RuntimeError("The new diagnostic identity was not isolated")
        if case == "short" and profiling["checks"][0]["reason"] != "insufficient_samples":
            raise RuntimeError("The short capture did not report insufficient samples")
        print(
            f"{case}: pytest PASS, diagnostics exit {diagnostic_exit}, profiling {profiling['status']}",
            flush=True,
        )


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("destination", type=Path, help="New directory for complete pilot evidence")
    run_pilot(parser.parse_args().destination.resolve())
