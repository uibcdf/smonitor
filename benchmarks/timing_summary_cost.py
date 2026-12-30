"""Measure CPU for profiling reports and atomic summary bundles."""

from json import dumps, loads
from pathlib import Path
from random import Random
from statistics import median
from tempfile import TemporaryDirectory
from time import process_time_ns

import smonitor


def _median_us(operation, iterations):
    samples = []
    for _ in range(5):
        start = process_time_ns()
        for _ in range(iterations):
            operation()
        samples.append((process_time_ns() - start) / iterations / 1_000)
    return round(median(samples), 2)


def measure(series_count):
    # Use independent managers for the two workloads through the normal public APIs.
    from smonitor.core import manager as manager_module

    manager_module._manager_singleton = manager_module.Manager()
    manager = smonitor.configure(
        handlers=[], event_buffer_size=0, profiling_buffer_size=0, profiling_max_series=0
    )
    keys = [f"analysis.phase_{index}" for index in range(series_count)]
    rng = Random(42)
    for key in keys:
        values = [rng.random() * 100 for _ in range(1024)]
        for value in values:
            manager.record_timing(key, value)

    expected = sorted(values)
    row = manager.report()["timings"][keys[-1]]
    assert row["p50_ms"] == expected[511] and row["p95_ms"] == expected[971]
    assert row["sample_count"] == row["count"] == 1024

    def update_then_report(updated_keys):
        for key in updated_keys:
            manager.record_timing(key, rng.random() * 100)
        manager.report()

    with TemporaryDirectory(prefix="smonitor-summary-cost-") as destination:
        path = Path(destination) / "summary.json"

        def export():
            smonitor.export_bundle(
                path, include_events=False, atomic=True, force=True, config_base=path.parent
            )

        report_us = _median_us(manager.report, 12)
        bundle_us = _median_us(export, 8)
        data = loads(path.read_text(encoding="utf-8"))
        assert data["events"] == [] and data["report"]["timings"] == manager.report()["timings"]
        sparse_us = _median_us(lambda: update_then_report(keys[:4]), 10)
        changed_us = _median_us(lambda: update_then_report(keys), 5)
        append_us = _median_us(lambda: manager.record_timing(keys[0], 1.0), 4_000)

    return {
        "series": series_count,
        "steady_report_us": report_us,
        "steady_atomic_bundle_us": bundle_us,
        "four_writes_then_report_us": sparse_us,
        "all_writes_then_report_us": changed_us,
        "record_one_timing_us": append_us,
    }


if __name__ == "__main__":
    print(dumps([measure(size) for size in (8, 128)]))
