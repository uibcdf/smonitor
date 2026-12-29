"""Measure CPU in microseconds per pair, unrelated exception or empty scope."""

from inspect import signature
from json import dumps
from statistics import median
from time import process_time_ns

from smonitor import profiling
from smonitor.profiling import CallObservation, NativeCallTarget, observe_calls


def leaf():
    return 1


def parent():
    return leaf()


def unrelated():
    raise LookupError


def _receiver_cost(repetitions, native):
    class Receiver:
        def work(self):
            return 0

    def count(items):
        return items.count(1)

    receivers = [[] if native else Receiver() for _ in range(32)]
    targets = {
        f"target_{i}": NativeCallTarget(count, list.count, obj) if native else obj.work
        for i, obj in enumerate(receivers)
    }

    def run():
        if native:
            return count(receivers[-1])
        return receivers[-1].work()

    samples = []
    for _ in range(5):
        with observe_calls(targets, identity="code" if native else "callable") as scope:
            started = process_time_ns()
            for _ in range(repetitions):
                run()
            samples.append(process_time_ns() - started)
        report = scope.report()
        assert report["status"] == "observed"
        assert report["threads"][0]["targets"]["target_31"]["calls"] == repetitions
    return round(median(samples) / repetitions / 1000, 2)


def _unselected_unwind_cost(repetitions):
    samples = []
    for _ in range(5):
        with observe_calls({"parent": parent}) as scope:
            started = process_time_ns()
            for _ in range(repetitions):
                try:
                    unrelated()
                except LookupError:
                    pass
            samples.append(process_time_ns() - started)
        report = scope.report()
        assert report["status"] == "observed" and not report["threads"]
        assert report["callbacks"] == repetitions
    return round(median(samples) / repetitions / 1000, 2)


def _empty_scope_cost():
    targets = {f"target_{i}": leaf.__code__.replace() for i in range(26)}
    samples = []
    for _ in range(21):
        scope = observe_calls(targets)
        started = process_time_ns()
        with scope:
            pass
        samples.append(process_time_ns() - started)
        assert scope.report()["status"] == "observed"
    return round(median(samples) / 1000, 2)


def measure(repetitions=4000):
    targets = {"parent": parent, "leaf": leaf}
    options = {"default": {}, "counts": {"mode": "counts"}}
    if "track_dependencies" in signature(CallObservation).parameters:
        options["tracked"] = {"track_dependencies": True}
        options["counts_tracked"] = {"mode": "counts", "track_dependencies": True}
        # The same script can measure revisions predating single-clock modes.
        try:
            observe_calls(targets, mode="wall")
        except profiling.ObservationError as error:
            if error.code != "SMONITOR-OBSERVATION-INVALID":
                raise
        else:
            for mode in ("wall", "cpu"):
                options[mode] = {"mode": mode}
                options[f"{mode}_tracked"] = {"mode": mode, "track_dependencies": True}
    if hasattr(profiling, "discover_calls"):
        options["discovery"] = {}
    results = {}
    for name, kwargs in options.items():
        timings = []
        for _ in range(5):
            scope = (
                profiling.discover_calls([__name__])
                if name == "discovery"
                else observe_calls(targets, **kwargs)
            )
            with scope as capture:
                started = process_time_ns()
                for _ in range(repetitions):
                    parent()
                timings.append(process_time_ns() - started)
            report = capture.report()
            if name == "discovery":
                assert report["status"] == "available"
                assert len(report["functions"]) == 2
                assert all(row["calls"] == repetitions for row in report["functions"])
                continue
            assert report["status"] == "observed"
            assert report["threads"][0]["targets"]["leaf"]["calls"] == repetitions
            if kwargs.get("track_dependencies"):
                assert len(report["dependencies"]) == 2
                assert all(row["calls"] == repetitions for row in report["dependencies"])
        results[name] = round(median(timings) / repetitions / 1000, 2)
    results["unselected_unwind"] = _unselected_unwind_cost(repetitions)
    results["empty_26"] = _empty_scope_cost()
    results["method_32"] = _receiver_cost(repetitions, native=False)
    results["native_32"] = _receiver_cost(repetitions, native=True)
    return results


if __name__ == "__main__":
    print(dumps(measure()))
