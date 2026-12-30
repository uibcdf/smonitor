import csv
import json
from datetime import datetime, timezone
from pathlib import Path

import pytest

import smonitor
import smonitor.profiling as profiling
from smonitor.core import decorator as decorator_module
from smonitor.core.manager import get_manager


def test_span_noop_when_profiling_disabled():
    smonitor.configure(profile="user", profiling=False, profiling_buffer_size=10)
    before = len(smonitor.report()["timeline"])
    with profiling.span("noop"):
        pass
    after = len(smonitor.report()["timeline"])
    assert after == before


def test_span_respects_sampling(monkeypatch):
    smonitor.configure(
        profile="user",
        profiling=True,
        profiling_buffer_size=10,
        profiling_sample_rate=0.2,
    )
    monkeypatch.setattr("random.random", lambda: 0.9)
    before = len(smonitor.report()["timeline"])
    with profiling.span("sampled-out"):
        pass
    after = len(smonitor.report()["timeline"])
    assert after == before


def test_export_timeline_json_and_csv(tmp_path: Path):
    hook_calls = []

    def hardware_hook():
        hook_calls.append(True)
        return {"device_count": 1}

    smonitor.configure(
        profile="user",
        profiling=True,
        profiling_buffer_size=10,
        profiling_sample_rate=1.0,
        profiling_hooks=[hardware_hook],
    )
    with profiling.span("block", detail="ok"):
        pass

    json_path = tmp_path / "timeline.json"
    csv_path = tmp_path / "timeline.csv"
    profiling.export_timeline(str(json_path), format="json")
    profiling.export_timeline(str(csv_path), format="csv")
    assert hook_calls == []

    (entry,) = json.loads(json_path.read_text(encoding="utf-8"))
    report = smonitor.report()
    assert hook_calls == [True]
    assert report["profiling_meta"] == {"device_count": 1}
    assert report["timeline"] == [entry]
    assert datetime.fromisoformat(entry["timestamp"]).tzinfo == timezone.utc
    with csv_path.open(encoding="utf-8", newline="") as stream:
        (csv_entry,) = csv.DictReader(stream)
    assert csv_entry == {key: str(value) for key, value in entry.items()}


def test_export_timeline_csv_empty_does_not_create_file(tmp_path: Path):
    manager = get_manager()
    manager._timeline.clear()
    smonitor.configure(profile="user", profiling=False, profiling_buffer_size=10)
    csv_path = tmp_path / "empty.csv"
    profiling.export_timeline(str(csv_path), format="csv")
    assert not csv_path.exists()


def test_export_timeline_invalid_format_raises(tmp_path: Path):
    smonitor.configure(profile="user", profiling=True, profiling_buffer_size=10)
    with pytest.raises(ValueError, match="Unsupported format"):
        profiling.export_timeline(str(tmp_path / "x.out"), format="yaml")


def test_signal_extra_factory_attaches_context_to_timeline():
    smonitor.configure(profile="user", profiling=True, profiling_buffer_size=10)

    def _selection_extra(args, kwargs):
        return {"selection": kwargs.get("selection")}

    @smonitor.signal(tags=["api", "demo"], extra_factory=_selection_extra)
    def sample(*, selection=None):
        return selection

    sample(selection="name CA")
    timeline = smonitor.report()["timeline"]
    entry = timeline[-1]
    assert entry["tags"] == ["api", "demo"]
    assert entry["meta"]["selection"] == "name CA"


def test_report_exposes_timings_by_tag():
    smonitor.configure(profile="user", profiling=True, profiling_buffer_size=10)

    @smonitor.signal(tags=["api", "structure"])
    def tagged():
        return 1

    tagged()
    report = smonitor.report()
    assert report["timings_by_tag"]["api"]["count"] >= 1
    assert report["timings_by_tag"]["structure"]["count"] >= 1


def test_reconfiguring_the_timeline_applies_the_new_limit_immediately():
    manager = smonitor.configure(handlers=[], profiling_buffer_size=4)
    for duration in (1.0, 2.0, 3.0, 4.0):
        manager.record_timing("pkg.work", duration, tags=["analysis"])

    smonitor.configure(profiling_buffer_size=2)
    report = smonitor.report()
    assert [entry["duration_ms"] for entry in report["timeline"]] == [3.0, 4.0]
    assert report["timings_by_tag"]["analysis"]["count"] == 2

    manager.record_timing("pkg.work", 5.0)
    assert [entry["duration_ms"] for entry in smonitor.report()["timeline"]] == [4.0, 5.0]

    smonitor.configure(profiling_buffer_size=0)
    assert smonitor.report()["timeline"] == []
    manager.record_timing("pkg.work", 6.0)
    assert smonitor.report()["timings"]["pkg.work"]["count"] == 6
    assert smonitor.report()["timeline"] == []

    smonitor.configure(profiling_buffer_size=3)
    manager.record_timing("pkg.work", 7.0)
    assert [entry["duration_ms"] for entry in smonitor.report()["timeline"]] == [7.0]


def test_manager_config_path_applies_the_timeline_limit(tmp_path):
    manager = smonitor.configure(handlers=[], profiling_buffer_size=4)
    manager.record_timing("pkg.work", 1.0)
    manager.record_timing("pkg.work", 2.0)
    config = tmp_path / "_smonitor.py"
    config.write_text('SMONITOR = {"profiling_buffer_size": 1}\n', encoding="utf-8")

    manager.configure(config_path=config, handlers=[])

    assert [entry["duration_ms"] for entry in smonitor.report()["timeline"]] == [2.0]


def test_profiling_series_limit_applies_immediately_and_preserves_coverage():
    manager = smonitor.configure(handlers=[], profiling_max_series=2)
    manager.record_timing("kept", 1)
    manager.record_timing("removed", 2)
    manager.record_timing("removed", 3)
    manager.record_timing("new", 4)
    manager.record_timing("new", 5)
    manager.record_timing("kept", 6)
    report = manager.report()
    assert list(report["timings"]) == ["kept", "removed"]
    assert report["timings"]["kept"]["count"] == 2
    assert report["profiling_omitted_records"] == 2
    assert [entry["key"] for entry in report["timeline"]] == ["kept", "removed", "removed", "kept"]

    smonitor.configure(profiling_max_series=1)
    report = manager.report()
    assert list(report["timings"]) == ["kept"]
    assert report["profiling_omitted_records"] == 4
    assert [entry["key"] for entry in report["timeline"]] == ["kept", "kept"]

    smonitor.configure(profiling_max_series=0)
    manager.record_timing("removed", 7)
    report = manager.report()
    assert "series_limited" not in report["timings"]["kept"]
    assert report["timings"]["removed"]["series_limited"] is True
    assert report["profiling_omitted_records"] == 4


def test_profiling_series_limit_config_and_environment(tmp_path, monkeypatch):
    from smonitor.config import validate_project_config

    bad = {"SMONITOR": {"profiling_max_series": True}}
    assert "nonnegative integer" in validate_project_config(bad)[0]
    with pytest.raises(ValueError, match="nonnegative integer"):
        smonitor.configure(profiling_max_series=-1)

    config = tmp_path / "_smonitor.py"
    config.write_text('SMONITOR = {"profiling_max_series": 3}\n', encoding="utf-8")
    manager = smonitor.configure(config_path=tmp_path)
    assert manager.config.profiling_max_series == 3
    monkeypatch.setenv("SMONITOR_PROFILING_MAX_SERIES", "2")
    manager = smonitor.configure(config_path=tmp_path)
    assert manager.config.profiling_max_series == 2


def test_timing_percentiles_use_recent_samples_and_totals_cover_the_session():
    manager = smonitor.configure(handlers=[], profiling_buffer_size=0)
    manager.record_timing("pkg.work", 9000.0)
    for duration in range(1, 2051):
        manager.record_timing("pkg.work", float(duration))
    manager.record_timing("pkg.other", 1.0, span=True)
    manager.record_timing("pkg.other", 3.0, span=True)

    report = smonitor.report()
    assert report["timeline"] == []
    assert report["timings"]["pkg.work"] == {
        "count": 2051,
        "sample_count": 1024,
        "p50_ms": 1538.0,
        "p95_ms": 1998.0,
        "max_ms": 9000.0,
    }
    assert report["timings"]["pkg.other"] == {
        "count": 2,
        "sample_count": 2,
        "p50_ms": 1.0,
        "p95_ms": 1.0,
        "max_ms": 3.0,
    }
    assert report["timings_by_module"]["pkg"] == {
        "count": 2053,
        "sample_count": 1026,
        "p50_ms": 1538.0,
        "p95_ms": 1998.0,
        "max_ms": 9000.0,
    }
    assert report["most_expensive_entries"][0] == {
        "key": "pkg.work",
        **report["timings"]["pkg.work"],
    }


def test_reports_sort_only_updated_sample_windows(monkeypatch):
    from smonitor.core import manager as manager_module

    manager = smonitor.configure(handlers=[], profiling_buffer_size=0)
    for duration in reversed(range(1024)):
        manager.record_timing("analysis", float(duration))
    for duration in (10.0, 20.0, 50.0):
        manager.record_timing("preparation", duration)

    sorts = []

    def count_sort(samples):
        sorts.append(len(samples))
        return sorted(samples)

    monkeypatch.setattr(manager_module, "sorted", count_sort, raising=False)
    first = manager.report()
    assert sorts == [1024, 3]
    expected = first["timings"]["analysis"].copy()
    first["timings"]["analysis"]["p95_ms"] = -1.0
    assert manager.report()["timings"]["analysis"] == expected
    assert sorts == [1024, 3]

    # The full window evicts its first sample even though the sample count stays fixed.
    manager.record_timing("analysis", 0.0)
    latest = smonitor.collect_bundle(include_events=False)["report"]["timings"]
    assert sorts == [1024, 3, 1024]
    assert latest["analysis"] == {
        "count": 1025,
        "sample_count": 1024,
        "p50_ms": 510.0,
        "p95_ms": 970.0,
        "max_ms": 1023.0,
    }
    assert latest["preparation"] == first["timings"]["preparation"]


def test_slow_signal_event_is_emitted_when_threshold_is_crossed():
    manager = smonitor.configure(
        profile="dev",
        profiling=False,
        event_buffer_size=10,
        slow_signal_ms=0.0,
        slow_signal_level="WARNING",
        handlers=[],
    )
    manager._event_buffer.clear()

    def _selection_extra(args, kwargs):
        return {"selection": kwargs.get("selection")}

    @smonitor.signal(tags=["api", "slow"], extra_factory=_selection_extra)
    def sample(*, selection=None):
        return selection

    original_perf_counter = decorator_module.perf_counter
    values = iter([0.0, 0.050])
    decorator_module.perf_counter = lambda: next(values)
    try:
        manager.configure(slow_signal_ms=10.0, slow_signal_level="WARNING")
        sample(selection="all")
    finally:
        decorator_module.perf_counter = original_perf_counter
        manager.configure(slow_signal_ms=0.0)

    event = manager.recent_events(limit=1)[0]
    assert event["code"] == "SMONITOR-SIGNAL-SLOW"
    assert event["level"] == "WARNING"
    assert event["source"] == f"{sample.__module__}.{sample.__name__}"
    assert event["extra"]["duration_ms"] == 50.0
    assert event["extra"]["threshold_ms"] == 10.0
    assert event["extra"]["selection"] == "all"
    assert event["tags"] == ["api", "slow"]
