"""Compare CPU cost for eligible calls and calls outside the discovery scope."""

from json import dumps
from statistics import median
from time import process_time_ns
from types import FunctionType

from smonitor.profiling import discover_calls


def leaf():
    return 1


def parent():
    return leaf()


def unrelated():
    return 0


# The mixed control runs an unrelated Python body in a different namespace.
external = FunctionType(unrelated.__code__, {"__name__": "other.provider"})


def mixed():
    for _ in range(48):
        external()
    return leaf()


def measure():
    results = {}
    for metric, operation, repetitions, included in (
        ("wall", parent, 2000, True),
        ("cpu", parent, 2000, True),
        ("calls", parent, 2000, True),
        ("wall", mixed, 1000, True),
        ("wall", unrelated, 40_000, False),
    ):
        packages = [__name__ if included else "other", "demo.structure", "units.api"]
        samples = []
        for _ in range(5):
            with discover_calls(packages, metric=metric) as scan:
                started = process_time_ns()
                for _ in range(repetitions):
                    operation()
                elapsed = process_time_ns() - started
            report = scan.report()
            assert report["coverage"]["tool_released"]
            assert report["coverage"]["callback_errors"] == 0
            if included:
                assert report["status"] == "available"
                assert len(report["functions"]) == 2
                assert all(row["calls"] == repetitions for row in report["functions"])
            else:
                assert report["status"] == "no_calls"
            samples.append(elapsed / repetitions)
        key = f"pair_{metric}_ns" if operation is parent else f"{operation.__name__}_ns"
        results[key] = round(median(samples))
    return results


if __name__ == "__main__":
    print(dumps(measure()))
