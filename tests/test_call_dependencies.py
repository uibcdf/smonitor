"""Scope-local aggregates for selected callers and callees."""

import json
import sys
from concurrent.futures import ThreadPoolExecutor

import pytest

from smonitor.profiling import (
    NativeCallTarget,
    ObservationError,
    analyze_bottlenecks,
    observe_calls,
)

supported = pytest.mark.skipif(not hasattr(sys, "monitoring"), reason="CPython 3.12+ capability")


def _edges(report):
    return {(item["parent"], item["target"]): item for item in report["dependencies"]}


@supported
def test_indexed_receivers_remain_distinct_across_callers_and_exceptions():
    class Worker:
        __hash__ = None

        def __eq__(self, other):
            raise AssertionError("application equality")

        def take(self, values):
            return values.pop()

    def another(values):
        return values.pop()

    a, b, unselected = Worker(), Worker(), Worker()
    first, second = [4, 3], [2, 1]
    selection = {
        "a": a.take,
        "b": b.take,
        "first": NativeCallTarget(a.take, list.pop, first),
        "second": NativeCallTarget(a.take, list.pop, second),
        "another": NativeCallTarget(another, list.pop, second),
    }
    with observe_calls(selection, identity="callable", track_dependencies=True) as scope:
        assert a.take(first) == 3
        assert b.take(second) == 1
        assert unselected.take(first) == 4
        assert another(second) == 2
        with pytest.raises(IndexError):
            b.take(first)
    report = scope.report()
    assert report["status"] == "observed"
    edges = _edges(report)
    assert set(edges) == {
        (None, "a"),
        (None, "b"),
        (None, "first"),
        (None, "another"),
        ("a", "first"),
        ("b", "second"),
        ("b", "first"),
    }
    assert edges["b", "first"]["unwinds"] == edges[None, "b"]["unwinds"] == 1
    assert edges[None, "b"]["calls"] == 2
    assert not scope._callables and not scope._native


@supported
def test_focused_stack_allocations_follow_peak_depth(monkeypatch):
    from smonitor import _call_observation as backend

    allocated = 0
    make_frame = backend._Frame

    def allocate(*args, **kwargs):
        nonlocal allocated
        allocated += 1
        return make_frame(*args, **kwargs)

    def leaf():
        return 1

    def parent():
        return leaf()

    monkeypatch.setattr(backend, "_Frame", allocate)
    with observe_calls({"parent": parent, "leaf": leaf}, track_dependencies=True) as scope:
        for _ in range(50):
            assert parent() == 1
        assert leaf() == 1
    report = scope.report()
    assert allocated <= 2
    assert report["status"] == "observed"
    assert report["open_frames_at_stop"] == 0
    edges = _edges(report)
    assert edges[None, "parent"]["calls"] == edges["parent", "leaf"]["calls"] == 50
    assert edges[None, "leaf"]["calls"] == 1


@supported
@pytest.mark.parametrize("mode", ["counts", "timings"])
def test_unrelated_unwind_counts_as_a_callback_without_closing_a_target(mode):
    def unrelated():
        raise LookupError("external")

    def leaf():
        try:
            unrelated()
        except LookupError:
            return 7

    def parent():
        return leaf()

    with observe_calls(
        {"parent": parent, "leaf": leaf}, mode=mode, track_dependencies=True
    ) as scope:
        assert parent() == 7
    report = scope.report()
    assert report["status"] == "observed" and report["callbacks"] == 5
    assert not report["unmatched_exits"]
    assert all(row["returns"] == 1 for row in report["threads"][0]["targets"].values())
    assert all(row["unwinds"] == 0 for row in report["dependencies"])
    assert "external" not in json.dumps(report)


@supported
@pytest.mark.parametrize(
    ("mode", "clock", "absent"),
    [("wall", "wall_ns", "thread_cpu_ns"), ("cpu", "thread_cpu_ns", "wall_ns")],
)
def test_single_clock_observations_read_only_the_selected_clock(monkeypatch, mode, clock, absent):
    def outer():
        return leaf()

    def leaf():
        return 1

    def disabled():
        raise AssertionError("unexpected per-call clock read")

    ticks = iter((10, 11, 16, 20, 25, 25))
    with observe_calls({"outer": outer, "leaf": leaf}, mode=mode, track_dependencies=True) as scope:
        # Scope totals have their own boundary samples in every mode.
        with monkeypatch.context() as patch:
            patch.setattr("time.perf_counter_ns", ticks.__next__ if mode == "wall" else disabled)
            patch.setattr("time.thread_time_ns", ticks.__next__ if mode == "cpu" else disabled)
            assert outer() == 1
            assert leaf() == 1
    report = scope.report()
    assert report["status"] == "observed" and report["mode"] == mode
    assert next(ticks, None) is None
    assert report["scope_wall_ns"] >= 0 and report["scope_process_cpu_ns"] >= 0
    targets = report["threads"][0]["targets"]
    edges = _edges(report)
    assert targets["outer"]["inclusive_" + clock] == 10
    assert targets["outer"]["selected_exclusive_" + clock] == 5
    assert targets["leaf"]["selected_exclusive_" + clock] == 5
    assert edges["outer", "leaf"]["inclusive_" + clock] == 5
    assert edges[None, "leaf"]["inclusive_" + clock] == 0
    for row in (*targets.values(), *edges.values()):
        assert row["inclusive_" + absent] is None
    assert all(row["selected_exclusive_" + absent] is None for row in targets.values())
    assert analyze_bottlenecks(report)["status"] == "available"


@supported
def test_reused_frames_reset_child_clocks_and_parent_on_a_later_exception(monkeypatch):
    def outer():
        pass

    def leaf():
        pass

    with observe_calls({"outer": outer, "leaf": leaf}, track_dependencies=True) as scope:
        with monkeypatch.context() as patch:
            wall = iter((1, 5, 12, 16, 20, 26, 30, 40))
            cpu = iter((1, 2, 4, 9, 11, 14, 18, 23))
            patch.setattr("time.perf_counter_ns", lambda: next(wall))
            patch.setattr("time.thread_time_ns", lambda: next(cpu))
            scope._start(outer.__code__, 0)
            scope._start(leaf.__code__, 0)
            scope._finish_python(leaf.__code__, 0, None, outcome="returns")
            scope._finish_python(outer.__code__, 0, None, outcome="returns")
            scope._start(outer.__code__, 0)
            scope._finish_python(outer.__code__, 0, None, outcome="unwinds")
            scope._start(leaf.__code__, 0)
            scope._finish_python(leaf.__code__, 0, None, outcome="returns")
    report = scope.report()
    assert report["status"] == "observed"
    targets = report["threads"][0]["targets"]
    assert targets["outer"]["inclusive_wall_ns"] == 21
    assert targets["outer"]["selected_exclusive_wall_ns"] == 14
    assert targets["outer"]["selected_exclusive_thread_cpu_ns"] == 9
    assert targets["leaf"]["selected_exclusive_wall_ns"] == 17
    assert targets["leaf"]["selected_exclusive_thread_cpu_ns"] == 7
    assert _edges(report)[None, "outer"]["unwinds"] == 1
    assert _edges(report)[None, "leaf"]["inclusive_wall_ns"] == 10


@supported
def test_dependencies_use_the_nearest_selected_parent_and_exact_clocks(monkeypatch):
    def outer():
        pass

    def inner():
        pass

    with observe_calls(
        {"parent": outer, "child": inner}, track_dependencies=True, workload_id="sample.v1"
    ) as observation:
        with monkeypatch.context() as patch:
            wall, cpu = iter((10, 20, 40, 60)), iter((3, 5, 10, 16))
            patch.setattr("smonitor._call_observation.time.perf_counter_ns", lambda: next(wall))
            patch.setattr("smonitor._call_observation.time.thread_time_ns", lambda: next(cpu))
            observation._start(outer.__code__, 0)
            observation._start(inner.__code__, 0)
            observation._finish_python(inner.__code__, 0, None, outcome="unwinds")
            observation._finish_python(outer.__code__, 0, None, outcome="returns")
    report = observation.report()
    assert report["workload_id"] == "sample.v1" and report["status"] == "observed"
    edges = _edges(report)
    assert set(edges) == {(None, "parent"), ("parent", "child")}
    assert edges["parent", "child"] == {
        "parent": "parent",
        "target": "child",
        "calls": 1,
        "unwinds": 1,
        "inclusive_wall_ns": 20,
        "inclusive_thread_cpu_ns": 5,
    }
    assert edges[None, "parent"]["inclusive_wall_ns"] == 50
    assert edges[None, "parent"]["inclusive_thread_cpu_ns"] == 13
    row = report["threads"][0]["targets"]["parent"]
    assert row["selected_exclusive_wall_ns"] == 30
    assert row["selected_exclusive_thread_cpu_ns"] == 8
    edges["parent", "child"]["calls"] = 20
    assert _edges(observation.report())["parent", "child"]["calls"] == 1


@supported
@pytest.mark.parametrize("mode", ["counts", "wall", "cpu", "timings"])
def test_unselected_alias_is_transparent_and_native_unwinds_are_counted(mode):
    items = ["private-value"]

    def leaf():
        return items.pop()

    def wrapper(f):
        def call():
            return f()

        return call

    ignored = wrapper(leaf)
    outer = wrapper(ignored)
    targets = {"outer": outer, "leaf": leaf, "pop": NativeCallTarget(leaf, list.pop, items)}
    with observe_calls(targets, identity="callable", mode=mode, track_dependencies=True) as capture:
        assert outer() == "private-value"
        with pytest.raises(IndexError):
            outer()
    report = capture.report()
    assert report["status"] == "observed"
    assert "private-value" not in json.dumps(report)
    edges = _edges(report)
    assert set(edges) == {(None, "outer"), ("outer", "leaf"), ("leaf", "pop")}
    for edge in edges.values():
        assert edge["calls"] == 2 and edge["unwinds"] == 1
        assert (edge["inclusive_wall_ns"] is None) == (mode in ("counts", "cpu"))
        assert (edge["inclusive_thread_cpu_ns"] is None) == (mode in ("counts", "wall"))
    assert analyze_bottlenecks(report)["status"] == "available"


@supported
@pytest.mark.parametrize("mode", ["wall", "cpu", "timings"])
def test_recursion_crosses_no_thread_boundaries(mode):
    def walk(depth):
        return 1 + walk(depth - 1) if depth else 1

    def launch(pool):
        return pool.submit(walk, 2).result(timeout=5) + walk(1)

    with ThreadPoolExecutor(max_workers=1) as pool:
        with observe_calls(
            {"launch": launch, "walk": walk}, threads="all", mode=mode, track_dependencies=True
        ) as capture:
            assert launch(pool) == 5
    edges = _edges(capture.report())
    assert edges["launch", "walk"]["calls"] == 1
    assert edges[None, "walk"]["calls"] == 1
    assert edges["walk", "walk"]["calls"] == 3
    assert len(edges) == 4
    assert analyze_bottlenecks(capture.report())["metric"] == ("cpu" if mode == "cpu" else "wall")


@supported
def test_default_report_keeps_its_original_shape():
    def work():
        return 1

    with observe_calls({"work": work}) as capture:
        work()
    report = capture.report()
    assert report["schema"] == "smonitor.call-observation@1"
    assert "workload_id" not in report and "dependencies" not in report


@pytest.mark.parametrize(
    "options",
    [
        {"track_dependencies": 1},
        {"mode": []},
        {"workload_id": ""},
        {"workload_id": "private/path"},
        {"workload_id": "x" * 129},
    ],
)
def test_invalid_tracking_options_are_rejected_before_entry(options):
    with pytest.raises(ObservationError) as caught:
        observe_calls({"f": lambda: None}, **options)
    assert caught.value.code == "SMONITOR-OBSERVATION-INVALID"
    assert "private" not in str(caught.value)
