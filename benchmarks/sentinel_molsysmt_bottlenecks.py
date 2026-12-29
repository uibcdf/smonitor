"""Local Sentinel control for repeated work in a MolSysMT contact analysis."""

from __future__ import annotations

import argparse
import json
import subprocess
import sys
from contextlib import nullcontext
from hashlib import file_digest, sha256
from inspect import unwrap
from pathlib import Path
from time import process_time_ns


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
            "--limit",
            "64",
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


def _compare_modes(destination, targets, measure, trials):
    """Balance position and immediate predecessor for all five conditions."""
    from smonitor.profiling import analyze_bottlenecks, observe_calls

    modes = ("plain", "counts", "wall", "cpu", "timings")
    orders = [
        [modes[(start + offset) % len(modes)] for offset in (0, 1, -1, 2, -2)]
        for start in range(len(modes))
    ]
    orders += [order[::-1] for order in orders]
    samples = {mode: [] for mode in modes}
    captures = {}
    reference = None
    for order in orders:
        for mode in order:
            if mode == "plain":
                samples[mode].append(measure(nullcontext()))
                continue
            scope = observe_calls(targets, mode=mode, track_dependencies=True)
            samples[mode].append(measure(scope))
            report = scope.report()
            ranking = analyze_bottlenecks(report)
            expected = {"counts": "calls", "timings": "wall"}.get(mode, mode)
            if ranking["status"] != "available" or ranking["metric"] != expected:
                raise RuntimeError("The recorded mode could not be ranked")
            (thread,) = report["threads"]
            signature = (
                {name: (row["calls"], row["unwinds"]) for name, row in thread["targets"].items()},
                {
                    (row["parent"], row["target"]): (row["calls"], row["unwinds"])
                    for row in report["dependencies"]
                },
            )
            if reference is None:
                reference = signature
            elif signature != reference:
                raise RuntimeError("Selected calls or dependencies changed between modes")
            captures[mode] = report
    for mode, report in captures.items():
        (destination / f"mode-{mode}.json").write_text(
            json.dumps(report, indent=2) + "\n", encoding="utf-8"
        )
    results = {"analyses_per_scope": trials, "orders": orders, "cpu_ns_per_analysis": samples}
    (destination / "modes.json").write_text(json.dumps(results, indent=2) + "\n", encoding="utf-8")


def _discover(destination, summarize, reference, counts, *, compare_modes):
    import numpy as np

    from smonitor.profiling import discover_calls, observe_calls

    trials = 3

    def measure(scope):
        started = process_time_ns()
        with scope:
            for _ in range(trials):
                matrix, observed = summarize(True)
                if not np.array_equal(matrix, reference) or not np.array_equal(observed, counts):
                    raise RuntimeError("The exploratory workload changed the scientific result")
        return (process_time_ns() - started) // trials

    namespaces = [__name__, "molsysmt.structure", "pyunitwizard.api"]
    cpu = {"plain": measure(nullcontext())}
    scan = discover_calls(namespaces, limit=32)
    cpu["discovery"] = measure(scan)
    report = scan.report()
    (destination / "discovery.json").write_text(
        json.dumps(report, indent=2) + "\n", encoding="utf-8"
    )
    scan.write_html(destination / "discovery.html")
    if report["status"] != "available":
        raise RuntimeError("Call discovery could not select targets")
    targets = scan.targets()
    focused = observe_calls(targets, track_dependencies=True)
    cpu["focused"] = measure(focused)
    if focused.report()["status"] != "observed":
        raise RuntimeError("The focused observation was incomplete")
    control = {"analyses_per_scope": trials, "packages": namespaces, "cpu_ns_per_analysis": cpu}
    (destination / "cost.json").write_text(json.dumps(control, indent=2) + "\n", encoding="utf-8")
    print("Selected functions", len(targets), "of", report["coverage"]["candidates"])
    print("Process CPU ns per analysis", cpu)
    if compare_modes:
        _compare_modes(destination, targets, measure, trials)
    return targets


def run(trajectory, destination, structures, repetitions, *, discover=False, compare_modes=False):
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

    # Warm up providers before either selection method.
    reference, counts = summarize(False)
    if reference.shape != (structures, 5, 5) or reference.dtype.kind != "b":
        raise ValueError("Unexpected reference contact map")
    if discover:
        targets = _discover(destination, summarize, reference, counts, compare_modes=compare_modes)
    else:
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
        if discover:
            # Use the known control only to verify an independently selected ranking.
            target = "molsysmt.structure.get_contacts.get_contacts"
            functions = {row["target"]: row["change"]["delta_calls"] for row in report["functions"]}
            if functions.get(target) != delta or not any(
                row["target"] == target and row["change"]["delta_calls"] == delta
                for row in report["dependencies"]
            ):
                raise RuntimeError("The discovered selection missed the repeated contact analysis")
            continue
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
    parser.add_argument("--discover", action="store_true", help="Select functions by package")
    parser.add_argument(
        "--compare-modes", action="store_true", help="Measure all modes on one discovered selection"
    )
    args = parser.parse_args()
    if args.compare_modes and not args.discover:
        parser.error("--compare-modes requires --discover")
    if not args.trajectory.is_file() or min(args.structures, args.repetitions) < 1:
        parser.error("Provide a local fixture and positive structure and repetition counts")
    run(
        args.trajectory,
        args.destination,
        args.structures,
        args.repetitions,
        discover=args.discover,
        compare_modes=args.compare_modes,
    )
