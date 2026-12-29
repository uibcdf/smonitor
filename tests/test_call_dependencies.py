"""Scope-local aggregates for selected callers and callees."""

import json
import sys
from concurrent.futures import ThreadPoolExecutor

import pytest

from smonitor.profiling import NativeCallTarget, ObservationError, observe_calls

supported = pytest.mark.skipif(not hasattr(sys, "monitoring"), reason="CPython 3.12+ capability")


def _edges(report):
    return {(item["parent"], item["target"]): item for item in report["dependencies"]}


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
def test_unselected_alias_is_transparent_and_native_unwinds_are_counted():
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
    with observe_calls(
        targets, identity="callable", mode="counts", track_dependencies=True
    ) as capture:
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
        assert edge["inclusive_wall_ns"] is None and edge["inclusive_thread_cpu_ns"] is None


@supported
def test_recursion_crosses_no_thread_boundaries():
    def walk(depth):
        return 1 + walk(depth - 1) if depth else 1

    def launch(pool):
        return pool.submit(walk, 2).result(timeout=5) + walk(1)

    with ThreadPoolExecutor(max_workers=1) as pool:
        with observe_calls(
            {"launch": launch, "walk": walk}, threads="all", track_dependencies=True
        ) as capture:
            assert launch(pool) == 5
    edges = _edges(capture.report())
    assert edges["launch", "walk"]["calls"] == 1
    assert edges[None, "walk"]["calls"] == 1
    assert edges["walk", "walk"]["calls"] == 3
    assert len(edges) == 4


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
