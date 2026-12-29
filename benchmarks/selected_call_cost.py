"""Measure observer CPU for a fixed pair of nested calls in fresh scopes."""

from inspect import signature
from json import dumps
from statistics import median
from time import process_time_ns

from smonitor.profiling import CallObservation, observe_calls


def leaf():
    return 1


def parent():
    return leaf()


def measure(repetitions=4000):
    targets = {"parent": parent, "leaf": leaf}
    options = {"default": {}}
    if "track_dependencies" in signature(CallObservation).parameters:
        options["tracked"] = {"track_dependencies": True}
    results = {}
    for name, kwargs in options.items():
        timings = []
        for _ in range(5):
            with observe_calls(targets, **kwargs) as capture:
                started = process_time_ns()
                for _ in range(repetitions):
                    parent()
                timings.append(process_time_ns() - started)
            report = capture.report()
            assert report["status"] == "observed"
            assert report["threads"][0]["targets"]["leaf"]["calls"] == repetitions
            if kwargs:
                assert len(report["dependencies"]) == 2
                assert all(row["calls"] == repetitions for row in report["dependencies"])
        results[name] = round(median(timings) / repetitions / 1000, 2)
    return results


if __name__ == "__main__":
    print(dumps(measure()))
