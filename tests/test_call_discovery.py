"""Package-scoped discovery and the handoff to focused measurement."""

import gc
import json
import subprocess
import sys
import threading
import weakref
from pathlib import Path
from types import FunctionType, SimpleNamespace

import pytest

import smonitor
from smonitor import profiling

supported = pytest.mark.skipif(not hasattr(sys, "monitoring"), reason="CPython 3.12+ capability")


def _module(name, source):
    namespace = {"__name__": name}
    exec(compile(source, "/private/machine/source.py", "exec"), namespace)
    return namespace


def _mock_call_clocks(monkeypatch, *, wall=None, cpu=None):
    # Replace discovery's clock sources without changing the enclosing scope clocks.
    monkeypatch.setattr(
        "smonitor._call_discovery.time", SimpleNamespace(perf_counter_ns=wall, thread_time_ns=cpu)
    )


@supported
def test_discovery_guide_runs_as_published(tmp_path, monkeypatch):
    guide = Path(__file__).parents[1] / "docs/content/developer/observation.md"
    section = guide.read_text(encoding="utf-8").split("## Discover functions by package\n", 1)[1]
    example = section.split("```python\n", 1)[1].split("```", 1)[0]
    monkeypatch.chdir(tmp_path)
    demo = {"__name__": "example"}
    exec(compile(example, str(guide), "exec"), demo)
    assert [row["calls"] for row in demo["ranking"]["functions"]] == [10, 1]
    (row,) = demo["result"]["dependencies"]
    assert (row["parent"], row["target"], row["calls"]) == (
        "example.calculate",
        "example.square",
        10,
    )
    assert "example.square" in (tmp_path / "discovery.html").read_text(encoding="utf-8")


@supported
@pytest.mark.parametrize(
    ("metric", "mode"), [("wall", "wall"), ("cpu", "cpu"), ("calls", "counts")]
)
def test_discovery_page_recommends_a_replay_with_the_same_metric(tmp_path, metric, mode):
    app = _module("demo", "def work(): return 42")
    with profiling.discover_calls(["demo"], metric=metric) as scan:
        assert app["work"]() == 42
    page = scan.write_html(tmp_path / "report.html").read_text(encoding="utf-8")
    assert f'observe_calls(scan.targets(), mode="{mode}", track_dependencies=True)' in page
    with profiling.observe_calls(scan.targets(), mode=mode, track_dependencies=True) as focused:
        assert app["work"]() == 42
    assert profiling.analyze_bottlenecks(focused.report())["metric"] == metric


@supported
def test_discovery_selects_late_hot_code_and_hands_off_without_wrapping():
    app = _module(
        "demo.analysis",
        """
def cold():
    return 1

def leaf(value):
    return value

def operation(value):
    cold()
    for _ in range(6):
        leaf(value)
    return value
""",
    )
    with profiling.discover_calls(["demo"], metric="calls", limit=2) as discovered:
        assert app["operation"]("private-payload") == "private-payload"
    report = discovered.report()
    assert report["schema"] == "smonitor.call-discovery@1" and report["status"] == "available"
    assert [r["calls"] for r in report["functions"]] == [6, 1]
    assert report["omitted_functions"] == 1
    assert "private" not in json.dumps(report)
    targets = discovered.targets()
    assert list(targets) == [r["target"] for r in report["functions"]]
    assert targets["demo.analysis.leaf"] is app["leaf"].__code__
    targets.clear()
    report["functions"].clear()
    assert len(discovered.report()["functions"]) == 2
    with profiling.observe_calls(discovered.targets(), track_dependencies=True) as focused:
        assert app["operation"](3) == 3
    assert profiling.analyze_bottlenecks(focused.report())["functions"]
    assert all(not sys.monitoring.get_local_events(3, t) for t in discovered.targets().values())
    assert sys.monitoring.get_tool(3) is None


@supported
def test_discovery_uses_executing_namespace_and_only_the_entering_thread():
    app = _module("demo", "def target(): return 4")
    other = _module(
        "demo_backup",
        """
def wrapper():
    return target()
""",
    )
    other["wrapper"].__module__ = "demo"
    other["target"] = app["target"]
    previous = sys.getprofile(), sys.gettrace()
    with profiling.discover_calls(["demo"]) as scope:
        worker = threading.Thread(target=app["target"])
        worker.start()
        worker.join(5)
        assert other["wrapper"]() == 4
    assert previous == (sys.getprofile(), sys.gettrace())
    (row,) = scope.report()["functions"]
    assert row["target"] == "demo.target" and row["calls"] == 1
    assert row["inclusive_ns"] >= row["selected_exclusive_ns"] >= 0


@supported
def test_namespace_lookup_does_not_call_application_get():
    class Globals(dict):
        def get(self, *args):
            raise AssertionError("application lookup")

    original = _module("demo", "def work(): return 2")["work"]
    fn = FunctionType(original.__code__, Globals(__name__="demo"))
    with profiling.discover_calls(["demo"]) as scope:
        assert fn() == 2
    assert list(scope.targets()) == ["demo.work"]


@supported
@pytest.mark.parametrize("metric", ["wall", "cpu", "calls"])
def test_discovery_reads_only_the_requested_clock(metric, monkeypatch):
    app = _module("demo", "def outer(): return inner()\ndef inner(): return 3")
    reads = {"wall": 0, "cpu": 0}

    def clock(name):
        reads[name] += 1
        return reads[name] * 10

    _mock_call_clocks(monkeypatch, wall=lambda: clock("wall"), cpu=lambda: clock("cpu"))
    with profiling.discover_calls(["demo"], metric=metric) as scan:
        assert app["outer"]() == 3
    assert reads == {"wall": 4 if metric == "wall" else 0, "cpu": 4 if metric == "cpu" else 0}
    rows = {row["target"]: row for row in scan.report()["functions"]}
    outer, inner = rows["demo.outer"], rows["demo.inner"]
    assert outer["inclusive_ns"] == (None if metric == "calls" else 30)
    assert outer["selected_exclusive_ns"] == (None if metric == "calls" else 20)
    assert inner["selected_exclusive_ns"] == (None if metric == "calls" else 10)


@supported
def test_unrelated_calls_cannot_hide_later_approved_code_or_aliases():
    fn = _module("outside", "def work(): return 7")["work"]
    other = _module("outside", "def unrelated(): return 0")["unrelated"]
    approved = FunctionType(fn.__code__, {"__name__": "demo.core"})
    with profiling.discover_calls(["demo"]) as scan:
        assert fn() == approved() == 7
    assert list(scan.targets()) == ["demo.core.work"]
    assert scan.report()["functions"][0]["calls"] == 1
    with profiling.discover_calls(["demo"]) as interrupted:
        other()
        approved()
        fn()
    assert interrupted.report()["reason"] == "ambiguous_code"
    assert not interrupted.targets()


@supported
@pytest.mark.parametrize("metric", ["wall", "cpu"])
def test_recursive_cost_subtracts_each_child_once(metric, monkeypatch):
    app = _module(
        "demo",
        """
def child():
    raise ArithmeticError

def recurse(level):
    if level:
        return recurse(level - 1)
    try:
        child()
    except ArithmeticError:
        return 1
""",
    )
    clock = iter((100, 110, 120, 130, 145, 160))
    _mock_call_clocks(monkeypatch, **{metric: clock.__next__})
    with profiling.discover_calls(["demo"], metric=metric) as scan:
        assert app["recurse"](1) == 1
    outer, child = scan.report()["functions"]
    assert outer["calls"] == 2 and not outer["unwinds"]
    assert outer["inclusive_ns"] == 95 and outer["selected_exclusive_ns"] == 50
    assert child["unwinds"] == 1 and child["selected_exclusive_ns"] == 10


@supported
def test_discovery_reads_the_live_namespace_after_module_metadata_changes():
    namespace = _module("outside", "def work(): return 7")
    work = namespace["work"]
    work.__module__ = "demo.wrong"
    with profiling.discover_calls(["demo"], metric="calls") as scan:
        assert work() == 7
        namespace["__name__"] = "demo.late"
        assert work() == 7
        del namespace["__name__"]
        assert work() == 7
    report = scan.report()
    assert report["reason"] == "ambiguous_code"
    assert report["coverage"]["recorded_calls"] == 1 and not scan.targets()


@supported
def test_module_cache_saturation_preserves_late_code_and_capture_rules():
    app = _module("outside", "def work(): return 3")
    with profiling.discover_calls(["demo"]) as scan:
        for index in range(300):
            app["__name__"] = f"other.package_{index}"
            app["work"]()
        app["__name__"] = "demo.late"
        app["work"]()
    assert list(scan.targets()) == ["demo.late.work"]
    assert scan.report()["coverage"]["recorded_calls"] == 1
    assert "other.package" not in json.dumps(scan.report())
    with profiling.discover_calls(["demo"]) as hidden:
        app["work"]()
        with smonitor.diagnostic_scope(smonitor.METADATA_ONLY):
            app["work"]()
    assert hidden.report()["reason"] == "capture_restricted"
    assert not hidden.targets()


@supported
def test_clock_failure_at_exit_preserves_the_application_exception(monkeypatch):
    fn = _module("demo", "def fail(): raise LookupError('original')")["fail"]
    values = iter([5])
    _mock_call_clocks(monkeypatch, wall=values.__next__)
    with pytest.raises(LookupError, match="original"), profiling.discover_calls(["demo"]) as scan:
        fn()
    report = scan.report()
    assert report["reason"] == "observation_error"
    assert report["coverage"]["callback_errors"] == 1
    assert report["coverage"]["tool_released"] and not scan.targets()


@supported
def test_nested_clocks_and_unwinds_keep_original_outcome(monkeypatch):
    app = _module(
        "demo",
        """
def child():
    raise ValueError('private exception')

def parent():
    child()
""",
    )
    wall, cpu = iter((10, 20, 40, 44)), iter((2, 3, 10, 17))
    _mock_call_clocks(monkeypatch, wall=wall.__next__, cpu=cpu.__next__)
    with profiling.discover_calls(["demo"], metric="cpu") as scope:
        with pytest.raises(ValueError, match="private exception"):
            app["parent"]()
    result = scope.report()
    assert "private" not in json.dumps(result)
    parent, child = result["functions"]
    assert parent["inclusive_ns"] == 15 and parent["selected_exclusive_ns"] == 8
    assert child["inclusive_ns"] == child["selected_exclusive_ns"] == 7
    assert child["unwinds"] == parent["unwinds"] == 1


@supported
@pytest.mark.parametrize(
    ("options", "reason"),
    [
        ({"max_events": 1}, "event_limit"),
        ({"max_depth": 1}, "depth_limit"),
        ({"max_candidates": 1}, "candidate_limit"),
    ],
)
def test_exhausted_budget_never_returns_a_partial_shortlist(options, reason):
    app = _module("demo", "def outer(): return child()\ndef child(): return 42")
    with profiling.discover_calls(["demo"], **options) as scope:
        assert app["outer"]() == 42
    result = scope.report()
    assert result["status"] == "insufficient_evidence" and result["reason"] == reason
    assert not result["functions"] and not scope.targets()
    assert result["coverage"]["tool_released"] and sys.monitoring.get_tool(3) is None


@supported
def test_restricted_capture_withholds_the_selection_and_names():
    app = _module("demo", "def hidden(): return 42")
    with profiling.discover_calls(["demo"]) as scope:
        with smonitor.diagnostic_scope(smonitor.METADATA_ONLY):
            assert app["hidden"]() == 42
    assert scope.report()["reason"] == "capture_restricted"
    assert not scope.targets() and "hidden" not in json.dumps(scope.report())


@supported
def test_no_matching_calls_no_dynamic_execution_and_unsupported_bodies(tmp_path):
    app = _module("demo", "def sequence(): yield 42\nasync def task(): return 2")
    with profiling.discover_calls(["demo", "no_such_package"]) as scope:
        assert list(app["sequence"]()) == [42]
        app["task"]().close()
        exec("pass", app)
    assert "no_such_package" not in sys.modules
    assert scope.report()["status"] == "no_calls" and scope.targets() == {}
    assert scope.report()["coverage"]["skipped_entries"] >= 2
    page = scope.write_html(tmp_path / "empty.html").read_text(encoding="utf-8")
    assert "No matching calls" in page


@supported
def test_pass_handles_long_and_colliding_labels_and_excludes_payloads(tmp_path):
    app = _module("demo." + "x" * 80, "def work(value): return value")
    code = app["work"].__code__
    other = FunctionType(code.replace(), app)

    class Value:
        pass

    value = Value()
    ref = weakref.ref(value)
    with profiling.discover_calls(["demo"]) as scope:
        assert app["work"](value) is value and other(value) is value
    del value
    gc.collect()
    assert ref() is None
    assert len(scope.targets()) == 2 and all(len(key) <= 64 for key in scope.targets())
    with profiling.observe_calls(scope.targets()) as focused:
        other(1)
    assert focused.report()["status"] == "observed"
    out = scope.write_html(tmp_path / "report.html")
    page = out.read_text(encoding="utf-8")
    assert "Call discovery" in page and "private" not in page
    assert all(key in page for key in scope.targets())
    with pytest.raises(ValueError, match="already exists"):
        scope.write_html(out)


@supported
def test_discovery_reuses_ownership_and_closed_scope_guards():
    with profiling.discover_calls(["demo"]) as scope:
        for read in (scope.report, scope.targets):
            with pytest.raises(profiling.ObservationError):
                read()
        with pytest.raises(profiling.ObservationError) as conflict:
            with profiling.discover_calls(["demo"]):
                pytest.fail("slot stolen")
        assert conflict.value.code == "SMONITOR-OBSERVATION-CONFLICT"
    with pytest.raises(profiling.ObservationError):
        scope.__enter__()


@pytest.mark.parametrize(
    "packages", [None, "demo", [], [""], ["demo/secret"], ["*"], [42], ["a"] * 33]
)
def test_non_explicit_or_oversized_scopes_fail_before_monitoring(packages):
    with pytest.raises(profiling.ObservationError) as invalid:
        profiling.discover_calls(packages)
    assert invalid.value.code == "SMONITOR-DISCOVERY-INVALID"
    assert "secret" not in str(invalid.value)


@pytest.mark.parametrize(
    "options",
    [
        {"limit": True},
        {"limit": 65},
        {"metric": "memory"},
        {"max_candidates": 0},
        {"max_candidates": 4097},
    ],
)
def test_discovery_bounds(options):
    with pytest.raises(profiling.ObservationError) as invalid:
        profiling.discover_calls(["demo"], **options)
    assert invalid.value.code == "SMONITOR-DISCOVERY-INVALID"


@supported
@pytest.mark.parametrize("other", ["demo.other", "outside"])
def test_shared_code_across_globals_invalidates_the_selection(other, tmp_path):
    fn = _module("demo", "def calculate(): return 1")["calculate"]
    alias = FunctionType(fn.__code__, {"__name__": other})
    with profiling.discover_calls(["demo"]) as scope:
        assert fn() == alias() == 1
    assert scope.report()["reason"] == "ambiguous_code"
    assert not scope.targets()
    page = scope.write_html(tmp_path / "gap.html").read_text(encoding="utf-8")
    assert "Insufficient evidence" in page and "calculate" not in page


@supported
def test_newly_defined_bodies_are_found_and_other_codes_are_released():
    # Coverage's sys.monitoring backend keeps its own strong references to
    # executed code. Test collection with SMonitor as the only observer.
    program = """
import gc, json, sys, weakref
sys.path.insert(0, sys.argv[1])
from smonitor import profiling

with profiling.discover_calls(["demo"], metric="calls", limit=1) as scope:
    app = {"__name__": "demo.child"}
    exec("def first(): return 2\\ndef second(): return 4", app)
    code = weakref.ref(app["first"].__code__)
    app["first"]()
    app["second"]()
    app["second"]()
del app
gc.collect()
assert code() is None
assert list(scope.targets()) == ["demo.child.second"]
assert "thread" not in json.dumps(scope.report())
"""
    root = Path(smonitor.__file__).resolve().parents[1]
    subprocess.run([sys.executable, "-IB", "-c", program, str(root)], check=True, timeout=15)


@supported
def test_replay_counts_code_identity_and_balances_first_call_and_recursion():
    # Monitoring callbacks are invisible to other tools. Replay the start
    # and exit events directly as well as exercising live calls above.
    first = _module("demo", "def same(): return 1")["same"].__code__
    second = first.replace()
    with profiling.discover_calls([__name__], metric="calls") as scope:
        start = scope._start_callback()
        for code in (first, first, second):
            start(code, 0)
        for code in (second, first, first):
            scope._finish_python(code, 0, None, outcome="returns")
    assert list(scope.targets().values()) == [first, second]
    assert list(scope.targets().values())[1] is second
    assert [row["calls"] for row in scope.report()["functions"]] == [2, 1]
    assert scope.report()["coverage"]["open_frames"] == 0


@supported
def test_replay_records_nested_cpu_and_ignores_unrelated_unwinds(monkeypatch):
    app = _module("demo", "def outer(): pass\ndef inner(): pass")
    outer, inner = app["outer"].__code__, app["inner"].__code__
    clock = iter([2, 3, 8, 15])
    _mock_call_clocks(monkeypatch, cpu=clock.__next__)
    with profiling.discover_calls([__name__], metric="cpu") as scope:
        start = scope._start_callback()
        start(outer, 0)
        start(inner, 0)
        scope._unwind_event(_module.__code__, 0, None)
        scope._unwind_event(inner, 0, None)
        scope._finish_python(outer, 0, None)
    parent, child = scope.report()["functions"]
    assert parent["inclusive_ns"] == 13 and parent["selected_exclusive_ns"] == 8
    assert child["unwinds"] == 1 and child["selected_exclusive_ns"] == 5


@supported
def test_replay_rejects_a_duplicate_exit_and_keeps_the_slot_reusable():
    code = _module("demo", "def work(): pass")["work"].__code__
    with profiling.discover_calls([__name__]) as scope:
        scope._start_callback()(code, 0)
        scope._finish_python(code, 0, None)
        scope._finish_python(code, 0, None)
    assert scope.report()["reason"] == "observation_error" and not scope.targets()
    with profiling.discover_calls(["demo"]) as clean:
        scope._finish_python(code, 0, None)
    assert clean.report()["status"] == "no_calls"


@supported
@pytest.mark.parametrize(
    ("bounds", "reason"),
    [
        ({"max_candidates": 1}, "candidate_limit"),
        ({"max_depth": 1}, "depth_limit"),
        ({"max_events": 1}, "event_limit"),
    ],
)
def test_replay_interrupted_discovery_releases_every_local_event(bounds, reason):
    app = _module("demo", "def first(): pass\ndef second(): pass")
    codes = [app[name].__code__ for name in ("first", "second")]
    with profiling.discover_calls([__name__], **bounds) as scope:
        start = scope._start_callback()
        for code in codes:
            start(code, 0)
    assert scope.report()["reason"] == reason
    assert scope.report()["coverage"]["open_frames"] == 1
    assert not scope.targets()
    assert all(not sys.monitoring.get_local_events(3, code) for code in codes)


@supported
def test_callback_failure_preserves_native_failure_and_releases_slot(monkeypatch):
    fn = _module("demo", "def work(): raise KeyError('original')")["work"]

    def fail(*args):
        raise RuntimeError("internal error")

    scope = profiling.discover_calls(["demo"])
    scope.stop()
    monkeypatch.setattr(scope, "_register_candidate", fail)
    with pytest.raises(KeyError, match="original"), scope:
        fn()
    scope.stop()
    report = scope.report()
    assert report["reason"] == "observation_error" and not scope.targets()
    assert report["coverage"]["callback_errors"] == 1
    assert "original" not in json.dumps(report) and sys.monitoring.get_tool(3) is None


def test_unsupported_runtime_does_not_install_a_fallback(monkeypatch):
    prior = sys.getprofile()
    monkeypatch.delattr(sys, "monitoring", raising=False)
    with pytest.raises(profiling.ObservationError) as refused:
        with profiling.discover_calls(["demo"]):
            pytest.fail("ran unexpected body")
    assert refused.value.code == "SMONITOR-OBSERVATION-UNSUPPORTED"
    assert sys.getprofile() is prior
