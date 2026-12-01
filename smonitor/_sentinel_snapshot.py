"""Prepare an explicit, limited Sentinel exchange snapshot from a local bundle."""

from __future__ import annotations

import json
import re
from datetime import timedelta, timezone
from itertools import islice

from ._bundle_input import _mapping, _Redactions
from ._diagnostics import BundleRenderError
from ._html_report import (
    _count,
    _retained_codes,
    _timestamp_order,
    _write_document,
)
from ._profiling_comparison import _hide_profiling_names, _p95
from .bundle import _IDENTITY_CODE, _SENTINEL_SNAPSHOT_SCHEMA, _load_bundle

_MAX_SELECTION = 128
_MAX_COUNTER = 2**53 - 1
_TIMING_NAME = re.compile(r"[A-Za-z_][A-Za-z0-9_.:-]{0,127}\Z")
_VERSION = re.compile(r"([0-9]{1,5}\.[0-9]{1,5}\.[0-9]{1,5})(\+[A-Za-z0-9.]{1,64})?\Z")
_PYTHON_VERSION = re.compile(r"([0-9]{1,3}\.[0-9]{1,3})\.[0-9]{1,5}\Z")
_PYTHON_MINOR = re.compile(r"[0-9]{1,3}\.[0-9]{1,3}\Z")
_IMPLEMENTATIONS = {"CPython", "PyPy", "GraalPy"}
_SYSTEMS = {"Linux", "Darwin", "Windows", "FreeBSD"}
_ARCHITECTURES = {
    "x86_64",
    "AMD64",
    "aarch64",
    "arm64",
    "i386",
    "i686",
    "ppc64le",
    "s390x",
    "riscv64",
}
_SHARED_REDACTIONS = ("code", "fingerprint", "source", "human_summary.source", "human_summary.code")
_TOTALS = {"warnings_total", "errors_total", "events_buffered"}


def _bounded_count(value):
    count = _count(value)
    return count if count is not None and count <= _MAX_COUNTER else None


def _selected(values, pattern):
    values = list(islice(values, _MAX_SELECTION + 1))
    if len(values) > _MAX_SELECTION or any(
        not isinstance(value, str) or not pattern.fullmatch(value) for value in values
    ):
        raise BundleRenderError("SMONITOR-BUNDLE-SNAPSHOT-SELECTION")
    return dict.fromkeys(values)


def _match(value, pattern):
    return pattern.fullmatch(value) if isinstance(value, str) else None


def _canonical(value, known):
    return value if isinstance(value, str) and value in known else None


def _environment(bundle):
    result = {}
    version = _match(bundle.get("smonitor_version"), _VERSION)
    if version and version.group(0) != "0.0.0+unknown":
        result["smonitor_version"] = version.group(1)
        if version.group(2):
            result["development"] = True
    python = _mapping(bundle.get("python"))
    version = _match(python.get("version"), _PYTHON_VERSION)
    implementation = _canonical(python.get("implementation"), _IMPLEMENTATIONS)
    if version:
        result["python"] = {"version": version.group(1)}
        if implementation:
            result["python"]["implementation"] = implementation
    platform = _mapping(bundle.get("platform"))
    platform = {
        "system": _canonical(platform.get("system"), _SYSTEMS),
        "machine": _canonical(platform.get("machine"), _ARCHITECTURES),
    }
    if any(platform.values()):
        result["platform"] = {key: value for key, value in platform.items() if value}
    return result


def _shared_report(bundle, codes, timing_names, policy):
    report = bundle["report"]
    summary = {**report, **_mapping(bundle.get("triage"))}
    shared = {
        key: count
        for key in sorted(_TOTALS)
        if (count := _bounded_count(report.get(key))) is not None
    }
    available_codes = _retained_codes(summary, policy.fields, include_zero=True)
    if codes and available_codes is not None and "human_summary.code" not in policy.fields:
        shared["events_by_code"] = {
            code: count
            for code in codes
            if (count := _bounded_count(available_codes.get(code, 0))) is not None
        }

    timings = {}
    if not _hide_profiling_names(policy):
        available_timings = _mapping(report.get("timings"))
        for name in timing_names:
            detail = _mapping(available_timings.get(name))
            if detail.get("series_limited") is True:
                continue
            p95 = _p95(detail)
            if p95 is not None:
                timings[name] = {"p95_ms": p95}
                for key in ("sample_count", "count"):
                    if (count := _bounded_count(detail.get(key))) is not None:
                        timings[name][key] = count
    if timings:
        shared["timings"] = timings
    return shared


def _valid_environment(snapshot):
    if "smonitor_version" in snapshot:
        version = _match(snapshot["smonitor_version"], _VERSION)
        if not version or version.group(2):
            return False
    if "development" in snapshot and (
        snapshot["development"] is not True or "smonitor_version" not in snapshot
    ):
        return False
    if "python" in snapshot:
        python = snapshot["python"]
        if (
            not isinstance(python, dict)
            or python.keys() - {"version", "implementation"}
            or not _match(python.get("version"), _PYTHON_MINOR)
            or (
                "implementation" in python
                and not _canonical(python["implementation"], _IMPLEMENTATIONS)
            )
        ):
            return False
    if "platform" in snapshot:
        platform = snapshot["platform"]
        known = {"system": _SYSTEMS, "machine": _ARCHITECTURES}
        if (
            not isinstance(platform, dict)
            or not platform
            or any(
                key not in known or not _canonical(value, known[key])
                for key, value in platform.items()
            )
        ):
            return False
    return True


def _valid_report(report, fields):
    if not isinstance(report, dict) or report.keys() - (_TOTALS | {"events_by_code", "timings"}):
        return False
    if any(_bounded_count(report[key]) is None for key in _TOTALS & report.keys()):
        return False
    if "events_by_code" in report:
        codes = report["events_by_code"]
        if (
            {"code", "human_summary.code"}.intersection(fields)
            or not isinstance(codes, dict)
            or len(codes) > _MAX_SELECTION
            or any(
                not _match(code, _IDENTITY_CODE) or _bounded_count(count) is None
                for code, count in codes.items()
            )
        ):
            return False
    if "timings" in report:
        timings = report["timings"]
        if (
            {"source", "human_summary.source"}.intersection(fields)
            or not isinstance(timings, dict)
            or len(timings) > _MAX_SELECTION
        ):
            return False
        for name, timing in timings.items():
            if (
                not _match(name, _TIMING_NAME)
                or not isinstance(timing, dict)
                or timing.keys() - {"p95_ms", "count", "sample_count"}
                or _p95(timing) is None
                or any(
                    _bounded_count(timing[key]) is None
                    for key in {"count", "sample_count"} & timing.keys()
                )
            ):
                return False
    return True


def _valid_snapshot(snapshot):
    allowed = {
        "schema",
        "report",
        "redactions",
        "generated_at",
        "smonitor_version",
        "development",
        "python",
        "platform",
    }
    if (
        not isinstance(snapshot, dict)
        or snapshot.keys() - allowed
        or snapshot.get("schema") != _SENTINEL_SNAPSHOT_SCHEMA
        or not _valid_environment(snapshot)
    ):
        return False
    if "generated_at" in snapshot:
        value = snapshot["generated_at"]
        missing, timestamp = _timestamp_order(value)
        if (
            missing
            or timestamp.utcoffset() != timedelta(0)
            or timestamp.isoformat(timespec="seconds") != value
        ):
            return False
    redactions = snapshot.get("redactions")
    if (
        not isinstance(redactions, dict)
        or redactions.keys() != {"drop_extra", "drop_context", "redact_fields"}
        or redactions["drop_extra"] is not True
        or redactions["drop_context"] is not True
    ):
        return False
    fields = redactions["redact_fields"]
    return (
        isinstance(fields, list)
        and len(fields) <= len(_SHARED_REDACTIONS)
        and all(field in _SHARED_REDACTIONS for field in fields)
        and len(set(fields)) == len(fields)
        and _valid_report(snapshot.get("report"), fields)
    )


def prepare_snapshot(
    source, destination, *, allowed_codes=(), allowed_timings=(), environment=False
):
    """Write an allowlisted Sentinel snapshot to a new local JSON file."""
    codes = _selected(allowed_codes, _IDENTITY_CODE)
    timing_names = _selected(allowed_timings, _TIMING_NAME)
    try:
        bundle = _load_bundle(source)
    except (OSError, ValueError, RecursionError) as error:
        raise BundleRenderError("SMONITOR-BUNDLE-SNAPSHOT-INPUT") from error
    if "schema" in bundle or not isinstance(bundle.get("report"), dict):
        raise BundleRenderError("SMONITOR-BUNDLE-SNAPSHOT-INPUT")

    policy = _Redactions.from_bundle(bundle)
    fields = [name for name in _SHARED_REDACTIONS if name in policy.fields]
    snapshot = {
        "schema": _SENTINEL_SNAPSHOT_SCHEMA,
        "report": _shared_report(bundle, codes, timing_names, policy),
        "redactions": {"drop_extra": True, "drop_context": True, "redact_fields": fields},
    }
    missing, timestamp = _timestamp_order(bundle.get("generated_at"))
    if not missing:
        try:
            snapshot["generated_at"] = timestamp.astimezone(timezone.utc).isoformat(
                timespec="seconds"
            )
        except OverflowError:
            pass
    if environment:
        snapshot.update(_environment(bundle))
    return _write_document(destination, json.dumps(snapshot, indent=2, allow_nan=False) + "\n")
