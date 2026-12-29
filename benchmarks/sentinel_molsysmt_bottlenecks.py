"""Local Sentinel control for repeated work in a MolSysMT contact analysis."""

from __future__ import annotations

import argparse
import json
import subprocess
import sys
from hashlib import file_digest, sha256
from inspect import unwrap
from pathlib import Path


def _compare(destination, name, current, previous, metric):
    result = subprocess.run(
        [
            sys.executable,
            "-B",
            "-m",
            "smonitor.cli",
            "bottlenecks",
            destination / f"{current}.json",
            "--previous",
            destination / f"{previous}.json",
            "--metric",
            metric,
            "--out",
            destination / f"{name}.html",
        ],
        check=True,
        stdout=subprocess.PIPE,
    )
    (destination / f"{name}.json").write_bytes(result.stdout)
    data = json.loads(result.stdout)
    if data["status"] != "available":
        raise RuntimeError("The call observations could not be compared")
    return data


def run(trajectory, destination, structures, repetitions):
    import molsysmt as msm
    import numpy as np

    from smonitor.profiling import observe_calls

    destination.mkdir(mode=0o700, parents=True)
    with trajectory.open("rb") as stream:
        fixture = file_digest(stream, "sha256").hexdigest()
    workload = f"contacts.v1.{structures}.{repetitions}.{fixture}"
    system = msm.convert(
        str(trajectory), to_form="molsysmt.MolSys", structure_indices=range(structures)
    )

    def contacts():
        return msm.structure.get_contacts(
            system,
            selection='atom_name=="CA"',
            threshold="8 angstroms",
            pbc=False,
            use_gpu=False,
            parallel=False,
        )

    def summarize(recompute):
        matrix = contacts()
        counts = np.count_nonzero(contacts() if recompute else matrix, axis=(1, 2))
        return matrix, counts

    # Warm up providers and select the actual bodies behind shared wrappers.
    reference, counts = summarize(False)
    if reference.shape != (structures, 5, 5) or reference.dtype.kind != "b":
        raise ValueError("Unexpected reference contact map")
    targets = {
        "analysis.summarize": summarize,
        "analysis.contacts": contacts,
        "molsysmt.get_contacts": unwrap(msm.structure.get_contacts),
        "pyunitwizard.get_value": unwrap(msm.pyunitwizard.get_value),
    }
    digests = {}
    for name in ("baseline", "redundant", "reused"):
        digest = sha256()
        with observe_calls(targets, track_dependencies=True, workload_id=workload) as capture:
            for _ in range(repetitions):
                matrix, observed = summarize(name == "redundant")
                if not np.array_equal(matrix, reference) or not np.array_equal(observed, counts):
                    raise RuntimeError("The contact map or counts changed")
                digest.update(matrix.tobytes())
                digest.update(observed.astype("<i8").tobytes())
        digests[name] = digest.hexdigest()
        (destination / f"{name}.json").write_text(
            json.dumps(capture.report(), indent=2) + "\n", encoding="utf-8"
        )
    if len(set(digests.values())) != 1:
        raise RuntimeError("The three scientific outputs differ")
    (destination / "scientific.json").write_text(
        json.dumps(
            {"structures": structures, "repetitions": repetitions, "sha256": digests}, indent=2
        )
        + "\n",
        encoding="utf-8",
    )
    comparison = _compare(destination, "bottlenecks", "redundant", "baseline", "wall")
    _compare(destination, "cpu", "redundant", "baseline", "cpu")
    recovery = _compare(destination, "reuse", "reused", "redundant", "calls")
    for report, delta in ((comparison, repetitions), (recovery, -repetitions)):
        changes = {
            (row["parent"], row["target"]): row["change"]["delta_calls"]
            for row in report["dependencies"]
        }
        if (
            changes.get(("analysis.summarize", "analysis.contacts")) != delta
            or changes.get(("analysis.contacts", "molsysmt.get_contacts")) != delta
            or ("molsysmt.get_contacts", "pyunitwizard.get_value") not in changes
        ):
            raise RuntimeError("The selected call relationships did not match the control")
    print(destination / "bottlenecks.html")
    print("Scientific output", digests["baseline"])
    print("Contact calls", repetitions, 2 * repetitions, repetitions)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("trajectory", type=Path, help="Local traj_pentalanine.h5msm fixture")
    parser.add_argument("destination", type=Path, help="New private output directory")
    parser.add_argument("--structures", type=int, default=32)
    parser.add_argument("--repetitions", type=int, default=12)
    args = parser.parse_args()
    if not args.trajectory.is_file() or min(args.structures, args.repetitions) < 1:
        parser.error("Provide a local fixture and positive structure and repetition counts")
    run(args.trajectory, args.destination, args.structures, args.repetitions)
