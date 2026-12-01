"""Run and audit a local MolSysMT session with atomic Sentinel checkpoints."""

from __future__ import annotations

import argparse
import json
import subprocess
import sys
from pathlib import Path


def _audit(destination, filename, arguments, *, expected):
    result = subprocess.run(
        [sys.executable, "-B", "-m", "smonitor.cli", *map(str, arguments)],
        stdout=subprocess.PIPE,
        check=False,
    )
    (destination / filename).write_bytes(result.stdout)
    if result.returncode != expected:
        raise RuntimeError(f"{filename}: expected exit {expected}, got {result.returncode}")
    return json.loads(result.stdout)


def run_session(trajectory, destination, structures, repetitions, max_series, checkpoint_every):
    destination.mkdir(parents=True)
    runs = destination / "runs"
    benchmark = Path(__file__).with_name("sentinel_molsysmt.py")
    common = [
        "--structures",
        str(structures),
        "--repetitions",
        str(repetitions),
        "--batch-spans",
    ]
    cases = {
        "off": ["--mode", "off"],
        "reference": ["--mode", "reference"],
        "session": [
            "--mode",
            "limited",
            "--max-series",
            str(max_series),
            "--checkpoint-every",
            str(checkpoint_every),
        ],
    }
    metrics = {}
    for name, options in cases.items():
        folder = runs / name
        subprocess.run(
            [sys.executable, "-B", str(benchmark), str(trajectory), str(folder), *common, *options],
            check=True,
        )
        metrics[name] = json.loads((folder / "metrics.json").read_bytes())

    session = metrics["session"]
    for field in ("scientific_output_sha256", "workload_id", "smonitor_source", "molsysmt_source"):
        if any(record[field] != session[field] for record in metrics.values()):
            raise RuntimeError(f"Session captures differ in {field}")
    (destination / "scientific.json").write_text(
        json.dumps(
            {
                "structures": structures,
                "repetitions": repetitions,
                "sha256": session["scientific_output_sha256"],
            },
            indent=2,
        )
        + "\n",
        encoding="utf-8",
    )

    if not session["omitted_timing_records"] or session["profiling_series"] != max_series:
        raise RuntimeError("The session did not exercise the profiling series limit")
    if session["checkpoints"] != (repetitions - 1) // checkpoint_every:
        raise RuntimeError("The session did not publish the expected checkpoints")

    current = runs / "session" / "bundle.json"
    previous = runs / "reference" / "bundle.json"
    diagnostic = _audit(destination, "diagnostics.json", ["compare", current, previous], expected=0)
    code = "MSM-ERR-ARG-001"
    delta = diagnostic["code_delta"].get(code, {})
    if delta.get("before") != 0 or not delta.get("after"):
        raise RuntimeError("The diagnostic audit did not find the controlled cutoff error")

    policy = destination / "policy.json"
    policy.write_text(
        json.dumps(
            {
                "schema": "smonitor.profiling-policy@1",
                "workload_id": session["workload_id"],
                "checks": [
                    {
                        "name": "trajectory.rmsd",
                        "max_p95_increase_ms": 30,
                        "min_samples": min(20, repetitions),
                    },
                    {
                        "name": f"trajectory.batch.{repetitions}",
                        "max_p95_increase_ms": 30,
                        "min_samples": 1,
                    },
                ],
            },
            indent=2,
        )
        + "\n",
        encoding="utf-8",
    )
    profiling = _audit(
        destination,
        "profiling.json",
        ["compare", current, previous, "--profiling-policy", policy],
        expected=3,
    )
    stable, limited = profiling["checks"]
    if stable["status"] != "within_tolerance" or limited["reason"] != "profiling_series_limited":
        raise RuntimeError("The policy did not distinguish the retained and omitted timings")
    subprocess.run(
        [
            sys.executable,
            "-B",
            "-m",
            "smonitor.cli",
            "history",
            str(runs),
            "--reference",
            "reference",
            "--profiling-policy",
            str(policy),
            "--out",
            str(destination / "sentinel"),
        ],
        check=True,
    )
    print(f"Scientific output: {session['scientific_output_sha256']}")
    print(f"Diagnostic: {code} {delta['before']} -> {delta['after']}")
    print(f"Profiling: {stable['status']} for RMSD, {limited['reason']} for the last batch")
    for name, record in metrics.items():
        print(
            f"{name}: {record['workload_cpu_ms'] / repetitions:.2f} ms CPU per analysis, "
            f"{record['profiling_series']} retained series, {record['omitted_timing_records']} omissions, "
            f"{record['checkpoints']} intermediate checkpoints"
        )


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("trajectory", type=Path)
    parser.add_argument("destination", type=Path)
    parser.add_argument("--structures", type=int, default=32)
    parser.add_argument("--repetitions", type=int, default=24)
    parser.add_argument("--max-series", type=int, default=48)
    parser.add_argument("--checkpoint-every", type=int, default=6)
    args = parser.parse_args()
    if not args.trajectory.is_file():
        parser.error("Use a local MolSysMT pentalanine trajectory")
    if (
        min(args.structures, args.max_series, args.checkpoint_every) < 1
        or args.repetitions <= args.checkpoint_every
    ):
        parser.error("Use positive bounds and at least one intermediate checkpoint")
    run_session(
        args.trajectory,
        args.destination,
        args.structures,
        args.repetitions,
        args.max_series,
        args.checkpoint_every,
    )


if __name__ == "__main__":
    main()
