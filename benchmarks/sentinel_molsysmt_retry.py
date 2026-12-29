"""Compare a failed MolSysMT cutoff and a verified retry in one local capture."""

from __future__ import annotations

import argparse
import json
import subprocess
import sys
from hashlib import sha256
from pathlib import Path
from tempfile import TemporaryDirectory

_RULE = {
    "code": "MSM-ERR-ARG-001",
    "source": "molsysmt.structure.get_contacts.get_contacts",
    "argument": "threshold",
    "action": (
        "Use a finite, nonnegative scalar distance for threshold. "
        "For this control, check the 0.8 nm contact map against the 8 angstrom reference."
    ),
}


def run(trajectory, destination, structures):
    import molsysmt as msm
    import numpy as np
    from molsysmt._private.smonitor import ArgumentError

    import smonitor

    destination.mkdir(parents=True)
    manager = smonitor.configure(profile="qa", handlers=[], profiling=False, event_buffer_size=0)
    system = msm.convert(
        str(trajectory), to_form="molsysmt.MolSys", structure_indices=range(structures)
    )

    def contacts(cutoff):
        return msm.structure.get_contacts(
            system,
            selection='atom_name=="CA"',
            threshold=cutoff,
            pbc=False,
            parallel=False,
            use_gpu=False,
        )

    reference = contacts("8 angstroms")
    if reference.shape != (structures, 5, 5) or reference.dtype.kind != "b":
        raise ValueError("Unexpected reference contact map")

    def attempt(label, cutoff):
        with smonitor.diagnostic_scope(
            smonitor.CapturePolicy(arguments=False), safe_extra={"correlation_id": label}
        ):
            return contacts(cutoff)

    manager.configure(event_buffer_size=32)
    try:
        attempt("bad-unit", "8 ps")
    except ArgumentError as error:
        if error.code != _RULE["code"]:
            raise
    else:
        raise RuntimeError("MolSysMT accepted a time as a distance")

    retry = attempt("corrected-unit", "0.8 nm")
    passed = retry.dtype == reference.dtype and np.array_equal(reference, retry)
    check = "passed" if passed else "failed"
    scientific = {
        "structures": structures,
        "reference_sha256": sha256(reference.tobytes()).hexdigest(),
        "retry_sha256": sha256(retry.tobytes()).hexdigest(),
        "check": check,
    }
    (destination / "scientific.json").write_text(
        json.dumps(scientific, indent=2) + "\n", encoding="utf-8"
    )
    rules = destination / "rules.json"
    rules.write_text(json.dumps([_RULE], indent=2) + "\n", encoding="utf-8")
    with TemporaryDirectory(dir=destination) as private:
        capture = smonitor.export_bundle(
            Path(private) / "session.json",
            drop_context=True,
            redact_fields=["message", "extra.value", "extra.cause_message"],
        )
        command = [
            sys.executable,
            "-B",
            "-m",
            "smonitor.cli",
            "guidance",
            capture,
            "--rules",
            rules,
            "--previous-correlation-id",
            "bad-unit",
            "--correlation-id",
            "corrected-unit",
            "--retry-check",
            check,
            "--out",
            destination / "retry.html",
        ]
        result = subprocess.run(command, check=True, stdout=subprocess.PIPE)
    (destination / "retry.json").write_bytes(result.stdout)
    comparison = json.loads(result.stdout)
    matches = comparison["matches"]
    if len(matches) != 1 or matches[0]["observed"] != "previous_only":
        raise RuntimeError("Expected threshold guidance only for the failed attempt")
    if not passed or comparison["retry_check"] != check:
        raise RuntimeError("The retry did not reproduce the reference contact map")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("trajectory", type=Path, help="Local traj_pentalanine.h5msm fixture")
    parser.add_argument("destination", type=Path, help="New directory for the audit results")
    parser.add_argument("--structures", type=int, default=32)
    args = parser.parse_args()
    if not args.trajectory.is_file() or args.structures < 1:
        parser.error("Provide a local trajectory and a positive structure count")
    run(args.trajectory, args.destination, args.structures)
