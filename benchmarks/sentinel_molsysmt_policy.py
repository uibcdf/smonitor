"""Verify a Sentinel profiling policy against fresh MolSysMT captures."""

from __future__ import annotations

import argparse
import json
import math
import subprocess
import sys
from pathlib import Path


def run_pilot(trajectory, destination, structures, repetitions, max_increase, min_samples):
    destination.mkdir(parents=True)
    benchmark = Path(__file__).with_name("sentinel_molsysmt.py")
    captures = (
        ("reference", "reference", repetitions),
        ("repeat", "reference", repetitions),
        ("slowdown", "slowdown", repetitions),
        ("short", "limited", 2),
    )
    metrics = {}
    for name, mode, repeats in captures:
        subprocess.run(
            [
                sys.executable,
                "-B",
                str(benchmark),
                str(trajectory),
                str(destination / name),
                "--mode",
                mode,
                "--structures",
                str(structures),
                "--repetitions",
                str(repeats),
            ],
            check=True,
        )
        metrics[name] = json.loads((destination / name / "metrics.json").read_bytes())

    reference = metrics["reference"]
    for field in ("workload_id", "trajectory_sha256", "smonitor_source", "molsysmt_source"):
        if any(record[field] != reference[field] for record in metrics.values()):
            raise RuntimeError(f"Pilot captures differ in {field}")
    if any(
        metrics[name]["scientific_output_sha256"] != reference["scientific_output_sha256"]
        for name in ("repeat", "slowdown")
    ):
        raise RuntimeError("Pilot scientific outputs differ")

    policy = destination / "policy.json"
    policy.write_text(
        json.dumps(
            {
                "schema": "smonitor.profiling-policy@1",
                "workload_id": reference["workload_id"],
                "checks": [
                    {
                        "name": "trajectory.rmsd",
                        "max_p95_increase_ms": max_increase,
                        "min_samples": min_samples,
                    }
                ],
            },
            indent=2,
        )
        + "\n",
        encoding="utf-8",
    )

    outcomes = (
        ("repeat", 0, "within_tolerance", None),
        ("slowdown", 1, "outside_tolerance", None),
        ("short", 3, "insufficient_evidence", "insufficient_samples"),
    )
    failures = []
    for name, expected_code, expected_status, expected_reason in outcomes:
        result_path = destination / f"{name}-comparison.json"
        with result_path.open("wb") as output:
            result = subprocess.run(
                [
                    sys.executable,
                    "-B",
                    "-m",
                    "smonitor.cli",
                    "compare",
                    str(destination / name / "bundle.json"),
                    str(destination / "reference" / "bundle.json"),
                    "--profiling-policy",
                    str(policy),
                ],
                stdout=output,
                check=False,
            )
        if result.returncode != expected_code:
            failures.append(f"{name}: expected exit {expected_code}, got {result.returncode}")
            continue
        comparison = json.loads(result_path.read_bytes())
        (check,) = comparison["checks"]
        if (comparison["status"], check["reason"]) != (expected_status, expected_reason):
            failures.append(f"{name}: unexpected policy evidence in {result_path}")
            continue
        print(
            f"{name}: exit {result.returncode}, {comparison['status']}, "
            f"P95 delta {check['delta_ms']:+.2f} ms, "
            f"samples {check['previous_samples']} -> {check['current_samples']}"
        )
    print(f"Scientific output SHA-256: {reference['scientific_output_sha256']}")
    if failures:
        raise RuntimeError("\n".join(failures))


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("trajectory", type=Path, help="Local traj_pentalanine.h5msm fixture")
    parser.add_argument("destination", type=Path, help="New directory for captures and results")
    parser.add_argument("--structures", type=int, default=512)
    parser.add_argument("--repetitions", type=int, default=24)
    parser.add_argument("--max-p95-increase-ms", type=float, default=30)
    parser.add_argument("--min-samples", type=int, default=20)
    args = parser.parse_args()
    if args.structures < 1 or not 2 < args.min_samples <= args.repetitions:
        parser.error("Use positive structures and 2 < min_samples <= repetitions")
    if not math.isfinite(args.max_p95_increase_ms) or args.max_p95_increase_ms < 0:
        parser.error("The maximum P95 increase must be finite and nonnegative")
    if not args.trajectory.is_file():
        parser.error("The trajectory must be a local file")

    run_pilot(
        args.trajectory,
        args.destination,
        args.structures,
        args.repetitions,
        args.max_p95_increase_ms,
        args.min_samples,
    )


if __name__ == "__main__":
    main()
