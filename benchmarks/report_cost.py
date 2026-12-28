"""Measure report CPU and peak traced allocation for distinct, actionable errors.

Run in a fresh interpreter with PYTHONPATH pointing to the source under test.
Setup, event emission and the traced allocation pass are outside the timed loop.
"""

import json
import tracemalloc
from statistics import median
from time import process_time_ns

import smonitor


def measure(count: int) -> dict:
    manager = smonitor.get_manager()
    manager.configure(
        handlers=[], capture_logging=False, capture_warnings=False, event_buffer_size=0
    )
    manager.configure(handlers=[], event_buffer_size=count)
    for i in range(count):
        manager.emit(
            "ERROR",
            "demo",
            source=f"module{i}",
            code=f"DEMO{i}",
            extra={"recommended_action": "action", "resource": str(i)},
        )

    report = manager.report()
    assert report["events_buffered"] == len(report["events_by_code"]) == count
    assert len(report["blocking_incidents"]) == min(10, count)
    iterations = 4 if count > 100 else 80
    times = []
    for _ in range(5):
        start = process_time_ns()
        for _ in range(iterations):
            manager.report()
        times.append((process_time_ns() - start) / iterations)
    tracemalloc.start()
    try:
        manager.report()
        peak = tracemalloc.get_traced_memory()[1]
    finally:
        tracemalloc.stop()
    return {"events": count, "median_cpu_us": median(times) / 1_000, "peak_bytes": peak}


if __name__ == "__main__":
    print(json.dumps([measure(count) for count in (0, 50, 3000)]))
