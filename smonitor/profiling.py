from __future__ import annotations

from contextlib import contextmanager
from time import perf_counter
from typing import Any

from ._call_observation import CallObservation, NativeCallTarget, observe_calls
from ._diagnostics import ObservationError
from ._process_observation import (
    ProcessFamilyObservation,
    linux_resource_snapshot,
    observe_process_family,
)
from .core.manager import get_manager

__all__ = [
    "span",
    "export_timeline",
    "observe_calls",
    "discover_calls",
    "analyze_bottlenecks",
    "CallObservation",
    "NativeCallTarget",
    "ObservationError",
    "observe_process_family",
    "ProcessFamilyObservation",
    "linux_resource_snapshot",
]


def discover_calls(
    packages,
    *,
    metric="wall",
    limit=10,
    max_candidates=512,
    max_events=100_000,
    max_depth=128,
    tool_id=3,
):
    """Discover synchronous Python calls in explicit packages on the current thread.

    After exit, report() returns a bounded ranking and targets() supplies code
    objects for a separate observe_calls scope. The operation runs only when
    invoked by the caller.
    """
    from ._call_discovery import _CallDiscovery

    return _CallDiscovery(
        packages,
        metric=metric,
        limit=limit,
        max_candidates=max_candidates,
        max_events=max_events,
        max_depth=max_depth,
        tool_id=tool_id,
    )


def analyze_bottlenecks(observation, *, previous=None, metric=None, limit=10):
    """Rank selected functions and dependencies from report dictionaries or JSON paths.

    The metric defaults to wall time for timed scopes and calls for count-only
    scopes. A comparison requires the same workload ID and target selection.
    """
    from ._bottlenecks import _analyze

    return _analyze(observation, previous=previous, metric=metric, limit=limit)


@contextmanager
def span(name: str, **meta: Any):
    try:
        manager = get_manager()
        do_profile = manager.config.profiling
        if do_profile and manager.config.profiling_sample_rate < 1.0:
            from random import random

            do_profile = random() <= manager.config.profiling_sample_rate
        start = perf_counter() if do_profile else None
    except Exception as exc:
        from .core.decorator import _signal_warning

        _signal_warning("span setup", name, exc)
        do_profile = False
    if not do_profile:
        yield
        return
    try:
        yield
    finally:
        try:
            duration_ms = (perf_counter() - start) * 1000.0
            manager.record_timing(name, duration_ms, span=True, meta=meta)
        except Exception as exc:
            from .core.decorator import _signal_warning

            _signal_warning("span finalization", name, exc)


def export_timeline(path: str, format: str = "json") -> None:
    """Write the retained profiling timeline as JSON or CSV."""
    if format not in ("json", "csv"):
        raise ValueError("Unsupported format")

    timeline = get_manager()._timeline_for_export()
    if format == "json":
        import json

        with open(path, "w", encoding="utf-8") as fh:
            json.dump(timeline, fh, ensure_ascii=False, indent=2)
        return
    if not timeline:
        return

    import csv

    keys = sorted({key for entry in timeline for key in entry})
    with open(path, "w", encoding="utf-8", newline="") as fh:
        writer = csv.DictWriter(fh, fieldnames=keys)
        writer.writeheader()
        writer.writerows(timeline)
