"""Measure steady-state CPU per emit and selected read in a fresh process.

Use PYTHONPATH to point the same script at each checkout. No handlers, I/O or
profiling hooks run during emission. Each buffered case fills its window first.
"""

import inspect
import json
from statistics import median
from time import process_time_ns

import smonitor


def median_us(call, iterations):
    samples = []
    for _ in range(5):
        start = process_time_ns()
        for _ in range(iterations):
            call()
        samples.append((process_time_ns() - start) / iterations)
    return round(median(samples) / 1_000, 2)


def measure():
    manager = smonitor.get_manager()
    manager.configure(
        handlers=[], capture_logging=False, capture_warnings=False, event_buffer_size=0
    )
    extra = {"resource": "sample", "options": {"indices": [1, 2, 3]}}
    emit = manager.emit

    def warn():
        emit("WARNING", "demo", code="DEMO", source="app.run", extra=extra)

    def below_threshold():
        emit("DEBUG", "demo", code="DEMO", source="app.run", extra=extra)

    @smonitor.signal(exception_level="DEBUG")
    def probe():
        raise LookupError("demo")

    def filtered_exception():
        try:
            probe()
        except LookupError:
            pass

    nested = warn
    for _ in range(3):
        nested = smonitor.signal(nested)

    warn()
    results = {
        "below_threshold": median_us(below_threshold, 2_000),
        "filtered_exception": median_us(filtered_exception, 1_000),
        "unbuffered": median_us(warn, 2_000),
        "nested_unbuffered": median_us(nested, 1_000),
    }
    if "preview_filtered" in inspect.signature(emit).parameters:

        def no_preview():
            return emit(
                "DEBUG", "demo", code="DEMO", source="app.run", extra=extra, preview_filtered=False
            )

        assert no_preview() == {}
        results["below_threshold_no_preview"] = median_us(no_preview, 2_000)
    manager.configure(handlers=[], silence=["app"])
    results["silenced"] = median_us(warn, 4_000)
    capacity = 3_000
    manager.configure(handlers=[], silence=[], event_buffer_size=capacity)
    assert not manager._handlers
    for _ in range(capacity):
        warn()
    assert manager.report()["events_buffered"] == capacity
    results["buffered"] = median_us(warn, 2_000)
    results["nested_buffered"] = median_us(nested, 1_000)
    assert manager.recent_events(1)[0]["context"]["depth"] == 3
    results["recent_one"] = median_us(lambda: manager.recent_events(1), 500)
    results["identity_one"] = median_us(lambda: smonitor.collect_identity_bundle(max_events=1), 100)
    assert manager.report()["events_by_code"] == {"DEMO": capacity}
    return results


if __name__ == "__main__":
    print(json.dumps(measure()))
