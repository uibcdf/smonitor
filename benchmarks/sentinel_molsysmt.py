"""Capture one local Sentinel comparison input from the MolSysMT pentalanine trajectory."""

from __future__ import annotations

import argparse
import json
from contextlib import nullcontext
from hashlib import file_digest, sha256
from pathlib import Path
from resource import RUSAGE_SELF, getrusage
from time import perf_counter, process_time


def measure(
    trajectory,
    destination,
    mode,
    structures,
    repetitions,
    *,
    max_series=0,
    checkpoint_every=0,
    batch_spans=False,
):
    import molsysmt as msm
    import numpy as np
    from molsysmt._private.smonitor import ArgumentError

    import smonitor
    from smonitor.profiling import span

    with trajectory.open("rb") as stream:
        trajectory_sha = file_digest(stream, "sha256").hexdigest()
    workload_id = f"pentalanine.v1.{structures}.{trajectory_sha}"

    def analyze(slowdown=False):
        with span("trajectory.load"):
            system = msm.convert(
                str(trajectory), to_form="molsysmt.MolSys", structure_indices=range(structures)
            )
        with span("trajectory.fit"):
            fitted = msm.structure.least_rmsd_fit(
                system, selection_fit="backbone", parallel=False, use_gpu=False
            )
        with span("trajectory.rmsd"):
            rmsd = msm.structure.get_rmsd(fitted, selection="backbone", reference_structure_index=0)
            if slowdown:
                for _ in range(2):
                    msm.structure.get_rmsd(
                        fitted, selection="backbone", reference_structure_index=0
                    )
            values = np.asarray(msm.pyunitwizard.get_value(rmsd, to_unit="nm"), dtype="<f8")
        with span("trajectory.contacts"):
            contacts = contact_map(fitted, "8 angstroms")
        return fitted, values, contacts

    def contact_map(fitted, threshold):
        return msm.structure.get_contacts(
            fitted,
            selection='atom_name=="CA"',
            threshold=threshold,
            pbc=False,
            parallel=False,
            use_gpu=False,
        )

    completed = 0
    manager = smonitor.configure(
        profile="qa",
        handlers=[],
        profiling=False,
        event_buffer_size=0,
        profiling_buffer_size=0,
        profiling_max_series=max_series,
        profiling_hooks=[lambda: {"workload_id": workload_id, "completed_analyses": completed}],
    )
    analyze()
    capturing = mode != "off"
    manager.configure(
        profiling=capturing, profiling_sample_rate=1.0, event_buffer_size=32 if capturing else 0
    )
    results = sha256()
    checkpoint_wall_ms = checkpoint_cpu_ms = 0.0
    checkpoints = 0
    path = destination / "bundle.json"
    wall, cpu = perf_counter(), process_time()
    for completed in range(1, repetitions + 1):
        batch = span(f"trajectory.batch.{completed}") if batch_spans else nullcontext()
        with batch:
            fitted, rmsd, contacts = analyze(mode == "slowdown")
        if rmsd.shape != (structures,) or not np.isfinite(rmsd).all():
            raise ValueError("Unexpected RMSD output")
        if contacts.shape != (structures, 5, 5) or contacts.dtype.kind != "b":
            raise ValueError("Unexpected contact-map output")
        results.update(rmsd.tobytes())
        results.update(contacts.tobytes())
        if checkpoint_every and completed % checkpoint_every == 0 and completed < repetitions:
            checkpoint_wall, checkpoint_cpu = perf_counter(), process_time()
            smonitor.export_bundle(
                path,
                include_events=False,
                drop_extra=True,
                drop_context=True,
                force=checkpoints > 0,
                atomic=True,
            )
            checkpoints += 1
            checkpoint_wall_ms += (perf_counter() - checkpoint_wall) * 1000
            checkpoint_cpu_ms += (process_time() - checkpoint_cpu) * 1000
    wall_ms = (perf_counter() - wall) * 1000 - checkpoint_wall_ms
    cpu_ms = (process_time() - cpu) * 1000 - checkpoint_cpu_ms
    peak_rss = getrusage(RUSAGE_SELF).ru_maxrss

    diagnostic_code = None
    if mode == "limited":
        try:
            contact_map(fitted, "8 ps")
        except ArgumentError as error:
            if error.code != "MSM-ERR-ARG-001":
                raise
            diagnostic_code = error.code
        else:
            raise RuntimeError("The diagnostic control accepted an invalid distance")

    wall, cpu = perf_counter(), process_time()
    bundle_path = smonitor.export_bundle(
        path,
        include_events=mode != "limited",
        drop_extra=True,
        drop_context=True,
        force=checkpoints > 0,
        atomic=checkpoint_every > 0,
    )
    export_wall_ms = (perf_counter() - wall) * 1000
    export_cpu_ms = (process_time() - cpu) * 1000
    bundle = json.loads(bundle_path.read_bytes())
    report = bundle["report"]
    if diagnostic_code and (
        bundle["events"] or report["events_by_code"].get(diagnostic_code, 0) < 1
    ):
        raise RuntimeError("The limited export lost the retained diagnostic count")
    return {
        "mode": mode,
        "structures": structures,
        "repetitions": repetitions,
        "trajectory_sha256": trajectory_sha,
        "workload_id": workload_id,
        "scientific_output_sha256": results.hexdigest(),
        "workload_wall_ms": wall_ms,
        "workload_cpu_ms": cpu_ms,
        "peak_rss_kib": peak_rss,
        "profiling_series": len(report["timings"]),
        "omitted_timing_records": report.get("profiling_omitted_records", 0),
        "checkpoints": checkpoints,
        "checkpoint_cpu_ms": checkpoint_cpu_ms,
        "export_wall_ms": export_wall_ms,
        "export_cpu_ms": export_cpu_ms,
        "bundle_bytes": bundle_path.stat().st_size,
        "retained_events": report["events_buffered"],
        "exported_rows": len(bundle["events"]),
        "diagnostic_code": diagnostic_code,
        "timings": {
            name: timing
            for name, timing in report["timings"].items()
            if name.startswith("trajectory.")
        },
        "smonitor_source": smonitor.__file__,
        "molsysmt_source": msm.__file__,
    }


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("trajectory", type=Path, help="Local traj_pentalanine.h5msm fixture")
    parser.add_argument("destination", type=Path, help="New directory for the bundle and metrics")
    parser.add_argument(
        "--mode", choices=("off", "reference", "slowdown", "limited"), required=True
    )
    parser.add_argument("--structures", type=int, default=512)
    parser.add_argument("--repetitions", type=int, default=24)
    parser.add_argument("--max-series", type=int, default=0)
    parser.add_argument("--checkpoint-every", type=int, default=0)
    parser.add_argument(
        "--batch-spans", action="store_true", help="Use a distinct name per analysis"
    )
    args = parser.parse_args()
    if not args.trajectory.is_file():
        parser.error("The trajectory must be a local file")
    if args.structures < 1 or args.repetitions < 1:
        parser.error("Structures and repetitions must be positive")
    if args.max_series < 0 or args.checkpoint_every < 0:
        parser.error("The series cap and checkpoint interval must be nonnegative")
    args.destination.mkdir(parents=True)
    result = measure(
        args.trajectory,
        args.destination,
        args.mode,
        args.structures,
        args.repetitions,
        max_series=args.max_series,
        checkpoint_every=args.checkpoint_every,
        batch_spans=args.batch_spans,
    )
    (args.destination / "metrics.json").write_text(json.dumps(result, indent=2) + "\n")


if __name__ == "__main__":
    main()
