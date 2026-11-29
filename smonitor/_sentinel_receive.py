"""Receive explicit Sentinel snapshots into a local history."""

from __future__ import annotations

import json
import os
import re
from contextlib import contextmanager
from errno import EACCES, EAGAIN, EDEADLK
from pathlib import Path
from tempfile import NamedTemporaryFile
from time import time_ns

from ._diagnostics import BundleRenderError
from ._sentinel_snapshot import _bounded_count, _valid_snapshot
from .bundle import _SENTINEL_RECEIPT_SCHEMA

_MAX_SNAPSHOT_BYTES = 64 * 1024
_MAX_RECEIPT_BYTES = _MAX_SNAPSHOT_BYTES + 512
_RUN_NAME = re.compile(r"[a-z0-9][a-z0-9_-]{0,63}\Z")
_DAY_NS = 86_400 * 1_000_000_000
_RETIRED = ".retired-revision"
_TOKEN_PATTERN = re.compile(rb"[A-Za-z0-9_-]{32,128}\Z")


def _valid_key(run, revision):
    return (
        isinstance(run, str)
        and _RUN_NAME.fullmatch(run) is not None
        and bool(_bounded_count(revision))
    )


def _unique_object(pairs):
    result = {}
    for key, value in pairs:
        if key in result:
            raise ValueError
        result[key] = value
    return result


def _read_bytes(path, limit):
    if not path.is_file():
        raise ValueError
    with path.open("rb") as stream:
        raw = stream.read(limit + 1)
    if len(raw) > limit:
        raise ValueError
    return raw


def _decode_json(raw):
    return json.loads(raw.decode("utf-8"), object_pairs_hook=_unique_object)


def _read_writer_token(path):
    try:
        key = _read_bytes(Path(path), 256).strip()
        if not _TOKEN_PATTERN.fullmatch(key):
            raise ValueError
    except (OSError, ValueError) as error:
        raise BundleRenderError("SMONITOR-BUNDLE-RECEIVE-TOKEN") from error
    return key


def _receipt_snapshot(receipt):
    if (
        not isinstance(receipt, dict)
        or receipt.keys() != {"schema", "run", "revision", "snapshot"}
        or receipt["schema"] != _SENTINEL_RECEIPT_SCHEMA
        or not _valid_key(receipt["run"], receipt["revision"])
        or not _valid_snapshot(receipt["snapshot"])
    ):
        raise ValueError
    return receipt["snapshot"]


@contextmanager
def _run_lock(path):
    if path.is_symlink():
        raise BundleRenderError("SMONITOR-BUNDLE-RECEIVE-STORAGE")
    with path.open("a+b") as stream:
        fd = stream.fileno()
        try:
            if os.name == "nt":
                from msvcrt import LK_NBLCK, LK_UNLCK, locking

                stream.seek(0)
                locking(fd, LK_NBLCK, 1)
            else:
                from fcntl import LOCK_EX, LOCK_NB, LOCK_UN, flock

                flock(fd, LOCK_EX | LOCK_NB)
        except OSError as error:
            if error.errno in {EACCES, EAGAIN, EDEADLK}:
                raise BundleRenderError("SMONITOR-BUNDLE-RECEIVE-BUSY") from error
            raise
        try:
            yield
        finally:
            if os.name == "nt":
                locking(fd, LK_UNLCK, 1)
            else:
                flock(fd, LOCK_UN)


def _write_receipt(destination, receipt):
    payload = json.dumps(receipt, sort_keys=True, separators=(",", ":"), allow_nan=False)
    temporary = None
    try:
        with NamedTemporaryFile(
            dir=destination.parent, prefix=".incoming-", delete=False
        ) as stream:
            temporary = Path(stream.name)
            stream.write(payload.encode("ascii") + b"\n")
            stream.flush()
            os.fsync(stream.fileno())
        temporary.replace(destination)
    finally:
        if temporary is not None:
            temporary.unlink(missing_ok=True)


def _stored_receipt(path, run):
    record = _decode_json(_read_bytes(path, _MAX_RECEIPT_BYTES))
    _receipt_snapshot(record)
    if record["run"] != run:
        raise ValueError
    return record


def _retired_revision(marker):
    if marker.is_symlink():
        raise ValueError
    if not marker.exists():
        return 0
    revision = _decode_json(_read_bytes(marker, 32))
    if not _bounded_count(revision):
        raise ValueError
    return revision


def prune_history(directory, *, days, apply=False):
    """Plan or remove expired receipts while preserving their revision floor."""
    result = {"eligible": [], "removed": [], "skipped": []}
    cutoff = time_ns() - days * _DAY_NS
    try:
        folders = sorted(Path(directory).iterdir())
    except OSError as error:
        raise BundleRenderError("SMONITOR-BUNDLE-PRUNE-STORAGE") from error
    for folder in folders:
        if not folder.name.startswith("run-") or not _RUN_NAME.fullmatch(folder.name[4:]):
            continue
        run = folder.name[4:]
        path = folder / "bundle.json"
        try:
            if folder.is_symlink() or path.is_symlink():
                raise ValueError
            if not path.is_file() or path.stat().st_mtime_ns >= cutoff:
                continue
            if not apply:
                result["eligible"].append(_prune_entry(path, run))
                continue
            with _run_lock(folder / ".receive-lock"):
                if not path.is_file() or path.stat().st_mtime_ns >= cutoff:
                    continue
                entry = _prune_entry(path, run)
                marker = folder / _RETIRED
                result["eligible"].append(entry)
                revision = max(entry["revision"], _retired_revision(marker))
                _write_receipt(marker, revision)
                path.unlink()
                result["removed"].append(entry)
        except BundleRenderError as error:
            result["skipped"].append({"run": run, "reason": error.code})
        except (OSError, ValueError, RecursionError):
            result["skipped"].append({"run": run, "reason": "SMONITOR-BUNDLE-PRUNE-STORAGE"})
    return result


def _prune_entry(path, run):
    receipt = _stored_receipt(path, run)
    return {"run": run, "revision": receipt["revision"], "bytes": path.stat().st_size}


def receive_snapshot(source, directory, *, run, revision):
    """Validate and atomically store the latest explicit revision for one local run."""
    if not _valid_key(run, revision):
        raise BundleRenderError("SMONITOR-BUNDLE-RECEIVE-KEY")
    return _receive_bytes(_snapshot_bytes(source), directory, run=run, revision=revision)


def _snapshot_bytes(source):
    try:
        return _read_bytes(Path(source), _MAX_SNAPSHOT_BYTES)
    except (OSError, ValueError) as error:
        raise BundleRenderError("SMONITOR-BUNDLE-RECEIVE-INPUT") from error


def _parse_snapshot(raw):
    try:
        if not 0 < len(raw) <= _MAX_SNAPSHOT_BYTES:
            raise ValueError
        snapshot = _decode_json(raw)
    except (OSError, ValueError, RecursionError) as error:
        raise BundleRenderError("SMONITOR-BUNDLE-RECEIVE-INPUT") from error
    if not _valid_snapshot(snapshot):
        raise BundleRenderError("SMONITOR-BUNDLE-RECEIVE-INPUT")
    return snapshot


def _receive_bytes(raw, directory, *, run, revision):
    if not _valid_key(run, revision):
        raise BundleRenderError("SMONITOR-BUNDLE-RECEIVE-KEY")
    snapshot = _parse_snapshot(raw)
    folder = Path(directory) / f"run-{run}"
    destination = folder / "bundle.json"
    try:
        if folder.is_symlink():
            raise BundleRenderError("SMONITOR-BUNDLE-RECEIVE-STORAGE")
        folder.mkdir(parents=True, exist_ok=True)
        with _run_lock(folder / ".receive-lock"):
            if destination.is_symlink():
                raise BundleRenderError("SMONITOR-BUNDLE-RECEIVE-STORAGE")
            if destination.exists():
                previous = _stored_receipt(destination, run)
                if revision == previous["revision"] and snapshot == previous["snapshot"]:
                    return destination
                if revision <= previous["revision"]:
                    raise BundleRenderError("SMONITOR-BUNDLE-RECEIVE-REVISION")
            elif revision <= _retired_revision(folder / _RETIRED):
                raise BundleRenderError("SMONITOR-BUNDLE-RECEIVE-REVISION")
            _write_receipt(
                destination,
                {
                    "schema": _SENTINEL_RECEIPT_SCHEMA,
                    "run": run,
                    "revision": revision,
                    "snapshot": snapshot,
                },
            )
    except BundleRenderError:
        raise
    except (OSError, ValueError, RecursionError) as error:
        raise BundleRenderError("SMONITOR-BUNDLE-RECEIVE-STORAGE") from error
    return destination
