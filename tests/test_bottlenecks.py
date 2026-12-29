"""Measured selected time, frequency and workload comparison for Sentinel."""

import json
import sys
from copy import deepcopy
from pathlib import Path

import pytest

from smonitor import cli, profiling


@pytest.mark.skipif(not hasattr(sys, "monitoring"), reason="CPython 3.12+ capability")
def test_published_bottleneck_example_runs_in_a_fresh_directory(tmp_path, monkeypatch, capsys):
    guide = Path(__file__).parents[1] / "docs/content/developer/observation.md"
    section = guide.read_text(encoding="utf-8").split("## Find repeated work in Sentinel\n", 1)[1]
    example = section.split("```python\n", 1)[1].split("```", 1)[0]
    monkeypatch.chdir(tmp_path)
    exec(compile(example, str(guide), "exec"), {})
    assert _run(monkeypatch, "after.json", "--previous", "before.json", "--metric", "calls") == 0
    (row,) = json.loads(capsys.readouterr().out)["dependencies"]
    assert (row["parent"], row["target"], row["calls"]) == ("analysis", "sum", 2)


def _capture(calls=10, mean=6):
    def timing(n, total, own, cpu, own_cpu):
        return {
            "calls": n,
            "returns": n,
            "unwinds": 0,
            "inclusive_wall_ns": total,
            "selected_exclusive_wall_ns": own,
            "inclusive_thread_cpu_ns": cpu,
            "selected_exclusive_thread_cpu_ns": own_cpu,
        }

    work = calls * mean
    rows = {"analysis": timing(1, 20 + work, 20, 12 + calls, 12)}
    if calls:
        rows["units.value"] = timing(calls, work, work, calls, calls)
    return {
        "schema": "smonitor.call-observation@1",
        "backend": "cpython.sys.monitoring",
        "workload_id": "opaque-workload",
        "identity": "code",
        "mode": "timings",
        "thread_scope": "current",
        "status": "observed",
        "tool_released": True,
        "callback_errors": 0,
        "observation_errors": 0,
        "unmatched_exits": 0,
        "open_frames_at_stop": 0,
        "dropped_entries": 0,
        "unattributed_entries": 0,
        "targets": [
            {"label": label, "kind": "python", "caller_identity": None}
            for label in ("analysis", "units.value")
        ],
        "threads": [
            {
                "sequence": 0,
                "native_thread_id": 987654321,
                "python_thread_id": 123456789,
                "targets": rows,
            }
        ],
        "dependencies": [
            {
                "parent": None if tag == "analysis" else "analysis",
                "target": tag,
                **{
                    key: row[key]
                    for key in ("calls", "unwinds", "inclusive_wall_ns", "inclusive_thread_cpu_ns")
                },
            }
            for tag, row in rows.items()
        ],
    }


def test_more_calls_and_slower_calls_have_distinct_costs():
    before, after = _capture(), _capture(30, 7)
    frozen = deepcopy(after)
    result = profiling.analyze_bottlenecks(after, previous=before)
    assert result["status"] == "available"
    assert result["schema"] == "smonitor.bottlenecks@1"
    assert result["metric"] == "wall"
    leaf, parent = result["functions"]
    assert leaf["target"] == "units.value"
    assert leaf["selected_exclusive_ns"] == 210 and parent["selected_exclusive_ns"] == 20
    assert parent["inclusive_ns"] == 230
    assert parent["change"]["delta_ns"] == 0
    assert leaf["change"] == {
        "delta_calls": 20,
        "delta_ns": 150,
        "volume_effect_ns": 120,
        "cost_effect_ns": 30,
    }
    (edge,) = result["dependencies"]
    assert (edge["parent"], edge["target"]) == ("analysis", "units.value")
    assert edge["inclusive_ns"] == 210 and edge["change"] == leaf["change"]
    assert after == frozen
    payload = json.dumps(result)
    for hidden in ("opaque-workload", "987654321", "123456789", "thread_id"):
        assert hidden not in payload


@pytest.mark.skipif(not hasattr(sys, "monitoring"), reason="CPython 3.12+ capability")
def test_same_dependency_in_two_branches_identifies_only_the_repeated_work():
    def shared():
        return 1

    def unchanged():
        return sum(shared() for _ in range(5))

    def changed(n):
        return sum(shared() for _ in range(n))

    def capture(n):
        with profiling.observe_calls(
            {"fixed": unchanged, "variable": changed, "shared": shared},
            workload_id="same.fixture",
            track_dependencies=True,
        ) as scope:
            assert unchanged() + changed(n) == n + 5
        return scope.report()

    before, after = capture(1), capture(3)
    result = profiling.analyze_bottlenecks(after, previous=before, metric="calls", limit=1)
    (edge,) = result["dependencies"]
    assert edge["target"] == "shared" and edge["parent"] == "variable"
    assert edge["calls"] == 3 and edge["change"]["delta_calls"] == 2
    assert result["omitted_dependencies"] == 1
    assert result["functions"][0]["calls"] == 8


def test_wall_and_cpu_use_distinct_clocks_and_limit_only_after_ranking():
    capture = _capture()
    wall = profiling.analyze_bottlenecks(capture, limit=1)
    cpu = profiling.analyze_bottlenecks(capture, metric="cpu", limit=1)
    assert [f["target"] for f in wall["functions"]] == ["units.value"]
    assert wall["omitted_functions"] == 1 and wall["omitted_dependencies"] == 0
    assert cpu["functions"][0]["target"] == "analysis"
    assert cpu["functions"][0]["selected_exclusive_ns"] == 12
    assert cpu["dependencies"][0]["inclusive_ns"] == 10
    assert "change" not in cpu["dependencies"][0]


def test_older_observation_has_flat_costs_without_inferred_dependencies():
    capture = _capture()
    del capture["dependencies"], capture["workload_id"]
    result = profiling.analyze_bottlenecks(capture)
    assert result["coverage"]["current"]["dependencies_tracked"] is False
    assert result["dependencies"] == [] and len(result["functions"]) == 2
    assert (
        profiling.analyze_bottlenecks(capture, previous=capture)["reason"] == "workload_unavailable"
    )


@pytest.mark.parametrize("reverse", [False, True])
def test_one_sided_dependency_never_invents_a_mean_cost(reverse):
    first, second = _capture(0), _capture()
    if reverse:
        first, second = second, first
    result = profiling.analyze_bottlenecks(second, previous=first)
    (edge,) = result["dependencies"]
    assert edge["calls"] == (0 if reverse else 10)
    assert edge["change"]["delta_ns"] == (-60 if reverse else 60)
    assert edge["change"]["volume_effect_ns"] is edge["change"]["cost_effect_ns"] is None


@pytest.mark.parametrize(
    ("change", "reason"),
    [
        ({"status": "incomplete"}, "incomplete_observation"),
        ({"tool_released": False}, "incomplete_observation"),
        ({"dropped_entries": 1}, "incomplete_observation"),
        ({"workload_id": "other"}, "workload_mismatch"),
        ({"thread_scope": "all"}, "selection_mismatch"),
        ({"identity": "callable"}, "selection_mismatch"),
    ],
)
def test_incomplete_or_different_workload_has_no_ranking(change, reason):
    result = profiling.analyze_bottlenecks(_capture(), previous=_capture() | change)
    assert result["status"] == "insufficient_evidence" and result["reason"] == reason
    assert result["functions"] == result["dependencies"] == []


def _limited_capture(mode, calls=10):
    capture = _capture(calls)
    capture["mode"] = mode
    for row in [*capture["threads"][0]["targets"].values(), *capture["dependencies"]]:
        for key in row:
            if key.endswith("_ns") and not key.endswith(f"_{mode}_ns"):
                row[key] = None
    return capture


@pytest.mark.parametrize(("mode", "delta"), [("wall", 60), ("cpu", 10)])
def test_single_clock_comparison_uses_an_available_metric(mode, delta):
    current, previous = _limited_capture(mode, 20), _limited_capture(mode)
    result = profiling.analyze_bottlenecks(current, previous=previous)
    assert result["metric"] == mode and result["status"] == "available"
    assert result["functions"][0]["change"]["delta_ns"] == delta
    assert result["dependencies"][0]["change"]["volume_effect_ns"] == delta
    counts = profiling.analyze_bottlenecks(current, previous=previous, metric="calls")
    assert counts["dependencies"][0]["change"] == {"delta_calls": 10}
    mixed = profiling.analyze_bottlenecks(current, previous=_capture(), metric=mode)
    assert mixed["reason"] == "selection_mismatch"


@pytest.mark.parametrize(("mode", "missing"), [("cpu", "wall"), ("wall", "cpu")])
def test_cli_reports_a_missing_clock_without_ranking(tmp_path, monkeypatch, capsys, mode, missing):
    path, out = tmp_path / "scope.json", tmp_path / "scope.html"
    path.write_text(json.dumps(_limited_capture(mode)), encoding="utf-8")
    assert _run(monkeypatch, path) == 0
    assert json.loads(capsys.readouterr().out)["metric"] == mode
    assert _run(monkeypatch, path, "--previous", path, "--metric", missing, "--out", out) == 0
    result = json.loads(capsys.readouterr().out)
    assert result["status"] == "insufficient_evidence"
    assert result["reason"] == "timings_unavailable" and result["metric"] == missing
    assert result["functions"] == result["dependencies"] == []
    page = out.read_text(encoding="utf-8")
    assert "Insufficient evidence" in page and "<table>" not in page
    assert "--metric" in page


@pytest.mark.parametrize(
    ("edge", "key", "bad"),
    [
        (False, "inclusive_wall_ns", 0),
        (False, "selected_exclusive_wall_ns", 0),
        (True, "inclusive_wall_ns", 0),
        (True, "inclusive_thread_cpu_ns", None),
        (False, "inclusive_thread_cpu_ns", None),
        (False, "selected_exclusive_thread_cpu_ns", 11),
        (True, "inclusive_thread_cpu_ns", 21),
    ],
)
def test_single_clock_capture_rejects_inconsistent_durations(edge, key, bad):
    capture = _limited_capture("cpu")
    row = capture["dependencies"][0] if edge else capture["threads"][0]["targets"]["analysis"]
    row[key] = bad
    with pytest.raises(profiling.ObservationError) as caught:
        profiling.analyze_bottlenecks(capture, metric="calls")
    assert caught.value.code == "SMONITOR-BOTTLENECK-INPUT"


def test_counts_mode_omits_unmeasured_time():
    capture = _limited_capture("counts")
    result = profiling.analyze_bottlenecks(capture, previous=capture)
    assert result["metric"] == "calls" and result["functions"][0]["calls"] == 10
    assert result["functions"][0]["selected_exclusive_ns"] is None
    assert result["dependencies"][0]["change"] == {"delta_calls": 0}
    assert profiling.analyze_bottlenecks(capture, metric="cpu")["reason"] == "timings_unavailable"


def test_threads_are_aggregated_before_ranking():
    capture = _capture()
    capture["thread_scope"] = "all"
    other = deepcopy(capture["threads"][0])
    other["sequence"] = 1
    capture["threads"].append(other)
    for edge in capture["dependencies"]:
        for key in ("calls", "inclusive_wall_ns", "inclusive_thread_cpu_ns"):
            edge[key] *= 2
    result = profiling.analyze_bottlenecks(capture)
    assert result["functions"][0]["selected_exclusive_ns"] == 120
    assert result["dependencies"][0]["calls"] == 20


@pytest.mark.parametrize(
    "options", [{"limit": False}, {"limit": 0}, {"limit": 65}, {"metric": "private"}]
)
def test_invalid_ranking_options(options):
    with pytest.raises(profiling.ObservationError) as caught:
        profiling.analyze_bottlenecks(_capture(), **options)
    assert caught.value.code == "SMONITOR-BOTTLENECK-OPTIONS"


@pytest.mark.parametrize(
    "damage",
    [
        lambda d: d.update(schema="smonitor.bundle@1"),
        lambda d: d.update(threads=None),
        lambda d: d.update(workload_id="../secret"),
        lambda d: d["targets"].append(d["targets"][0]),
        lambda d: d["targets"][0].update(label="<script>"),
        lambda d: d["threads"][0]["targets"]["analysis"].update(returns=True),
        lambda d: d["threads"][0]["targets"]["analysis"].update(returns=0),
        lambda d: d["threads"][0]["targets"]["analysis"].update(selected_exclusive_wall_ns=79),
        lambda d: d["threads"][0]["targets"]["analysis"].update(selected_exclusive_wall_ns=200),
        lambda d: d["threads"][0]["targets"]["analysis"].update(
            inclusive_thread_cpu_ns=float("inf")
        ),
        lambda d: d["dependencies"].append(d["dependencies"][1]),
        lambda d: d["dependencies"][1].update(parent="unknown"),
        lambda d: d["dependencies"][1].update(target=[]),
        lambda d: d["dependencies"][1].update(calls=9),
        lambda d: d["dependencies"].pop(),
    ],
)
def test_malformed_evidence_is_rejected(damage):
    capture = _capture()
    damage(capture)
    with pytest.raises(profiling.ObservationError) as caught:
        profiling.analyze_bottlenecks(capture)
    assert caught.value.code == "SMONITOR-BOTTLENECK-INPUT"


def _run(monkeypatch, *options):
    monkeypatch.setattr(sys, "argv", ["smonitor", "bottlenecks", *map(str, options)])
    return cli.main()


def test_cli_and_offline_page_share_only_selected_data(tmp_path, monkeypatch, capsys):
    old, new, out = [tmp_path / path for path in ("before.json", "after.json", "report.html")]
    old.write_text(json.dumps(_capture()), encoding="utf-8")
    new.write_text(json.dumps(_capture(30, 7) | {"note": "hidden marker"}), encoding="utf-8")
    options = (new, "--previous", old, "--out", out, "--limit", 1)
    assert _run(monkeypatch, *options) == 0
    io = capsys.readouterr()
    data = json.loads(io.out)
    assert data == profiling.analyze_bottlenecks(new, previous=old, limit=1)
    page = out.read_text(encoding="utf-8")
    assert "units.value" in page and "analysis" in page
    assert "Call volume" in page and "Cost per call" in page
    assert "Selected dependencies" in page and "Selected functions" in page
    assert "default-src 'none'" in page
    for hidden in ("opaque-workload", "987654321", "hidden marker", str(tmp_path)):
        assert hidden not in page + io.out
    assert _run(monkeypatch, *options) == 2
    assert "SMONITOR-BUNDLE-RENDER-EXISTS" in capsys.readouterr().err
    assert page == out.read_text(encoding="utf-8")


@pytest.mark.parametrize("bad", ["{}", "{", '{"targets":[],"targets":[]}', None])
def test_cli_rejects_unusable_files_without_echoing_paths(bad, tmp_path, monkeypatch, capsys):
    path = tmp_path / "private-observation.json"
    if bad is not None:
        path.write_text(bad, encoding="utf-8")
    assert _run(monkeypatch, path) == 2
    io = capsys.readouterr()
    assert io.out == "" and "SMONITOR-BOTTLENECK-INPUT" in io.err and "private" not in io.err


@pytest.mark.parametrize(
    ("now", "old", "advice"),
    [
        (_capture(20, 9), _capture(), "contributed equally"),
        (_capture(10, 7), _capture(), "Cost per call contributed most"),
        (_capture(10, 7), _capture(0), "first appeared"),
        (_capture(0), _capture(), "No increase"),
        (_capture(), None, "Largest totals first"),
        (_capture(), _capture() | {"open_frames_at_stop": 1}, "Insufficient evidence"),
    ],
)
def test_html_explains_observations_and_missing_evidence(tmp_path, now, old, advice):
    from smonitor._html_bottlenecks import render_bottlenecks

    result = profiling.analyze_bottlenecks(now, previous=old)
    page = render_bottlenecks(result, tmp_path / "costs.html").read_text(encoding="utf-8")
    assert advice in page
    if result["status"] == "insufficient_evidence":
        assert "units.value" not in page and "<table>" not in page


def test_calls_view_excludes_clocks_and_timing_advice(tmp_path):
    from smonitor._html_bottlenecks import render_bottlenecks

    result = profiling.analyze_bottlenecks(_capture(20), previous=_capture(), metric="calls")
    page = render_bottlenecks(result, tmp_path / "calls.html").read_text(encoding="utf-8")
    assert "Check repeated work" in page
    assert "Self time" not in page and "Unselected functions" in page
    assert "Clock" not in page and "Δ calls" in page


def test_no_calls_and_no_tracking_are_different(tmp_path):
    from smonitor._html_bottlenecks import render_bottlenecks

    capture = _capture()
    del capture["dependencies"]
    result = profiling.analyze_bottlenecks(capture)
    assert (
        "track_dependencies=True" in render_bottlenecks(result, tmp_path / "one.html").read_text()
    )
    capture["threads"] = []
    empty = profiling.analyze_bottlenecks(capture)
    assert empty["status"] == "no_calls"
    assert "No selected calls" in render_bottlenecks(empty, tmp_path / "zero.html").read_text()


@pytest.mark.skipif(not hasattr(sys, "monitoring"), reason="CPython 3.12+ capability")
def test_real_observation_reconciles_recursive_time_and_rejects_truncation():
    def call(depth):
        return 1 + call(depth - 1) if depth else 1

    for limit, status in [(10, "available"), (1, "insufficient_evidence")]:
        with profiling.observe_calls(
            {"recursive": call}, max_events=limit, track_dependencies=True
        ) as scope:
            assert call(2) == 3
        report = scope.report()
        result = profiling.analyze_bottlenecks(report)
        assert result["status"] == status
        if limit == 10:
            assert result["functions"][0]["calls"] == 3
            assert result["dependencies"][0]["calls"] == 2
        else:
            assert result["coverage"]["current"]["gaps"]["dropped_entries"] == 2


def test_selection_changes_and_inconsistent_evidence():
    after = _capture()
    after["targets"][0].update(kind="native", caller_identity="code")
    assert (
        profiling.analyze_bottlenecks(after, previous=_capture())["reason"] == "selection_mismatch"
    )
    for field, value in (("threads", [{"sequence": 5}]), ("dependencies", None)):
        with pytest.raises(profiling.ObservationError):
            profiling.analyze_bottlenecks(_capture() | {field: value})
