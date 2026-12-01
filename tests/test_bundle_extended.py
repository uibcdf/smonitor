import json
from pathlib import Path

import pytest

import smonitor
from smonitor.bundle import (
    collect_bundle,
    compare_bundles,
    export_bundle,
    format_bundle_comparison_markdown,
    write_bundle,
)
from smonitor.core.manager import get_manager


def test_collect_bundle_since_invalid_is_ignored(tmp_path: Path):
    (tmp_path / "_smonitor.py").write_text("SMONITOR = {}\n")
    smonitor.configure(profile="user", handlers=[], event_buffer_size=5, enabled=True)
    smonitor.emit("WARNING", "a", source="x", code="X1")
    data = collect_bundle(since="not-an-iso-date")
    assert data["events"]


def test_collect_bundle_since_filters_and_skips_bad_timestamp(tmp_path: Path):
    (tmp_path / "_smonitor.py").write_text("SMONITOR = {}\n")
    manager = get_manager()
    smonitor.configure(profile="user", handlers=[], event_buffer_size=10, enabled=True)
    smonitor.emit("WARNING", "a", source="x", code="X1")
    # Inject malformed timestamp event to cover tolerant path.
    manager._event_buffer.append({"timestamp": "bad-date", "message": "bad"})
    data = collect_bundle(since="2999-01-01T00:00:00+00:00")
    assert data["events"] == []


def test_collect_bundle_since_keeps_recent_and_drop_extra_and_redact_non_dict_path(tmp_path: Path):
    (tmp_path / "_smonitor.py").write_text("SMONITOR = {}\n")
    manager = get_manager()
    smonitor.configure(profile="user", handlers=[], event_buffer_size=10, enabled=True)
    smonitor.emit("WARNING", "a", source="x", code="X1", extra={"secret": "v"})
    # Inject event with non-dict extra so redact path traverses a non-dict segment.
    manager._event_buffer.append(
        {
            "timestamp": "2099-01-01T00:00:00+00:00",
            "level": "WARNING",
            "message": "b",
            "source": "x",
            "extra": ["not-dict"],
        }
    )
    data = collect_bundle(
        since="2000-01-01T00:00:00+00:00",
        drop_extra=True,
        redact_fields=["extra.secret"],
    )
    assert data["events"]
    assert all("extra" not in event for event in data["events"])


def test_write_bundle_directory_and_append_events(tmp_path: Path):
    (tmp_path / "_smonitor.py").write_text("SMONITOR = {}\n")
    smonitor.configure(profile="user", handlers=[], event_buffer_size=10, enabled=True)
    smonitor.emit("WARNING", "one", source="x", code="X1")
    out_dir = tmp_path / "outdir"
    write_bundle(out_dir, append_events=False, force=True)
    events_path = out_dir / "events.jsonl"
    initial_lines = events_path.read_text(encoding="utf-8").strip().splitlines()
    assert len(initial_lines) >= 1

    smonitor.emit("WARNING", "two", source="x", code="X2")
    write_bundle(out_dir, append_events=True, force=True)
    later_lines = events_path.read_text(encoding="utf-8").strip().splitlines()
    assert len(later_lines) >= len(initial_lines)


def test_write_bundle_existing_json_and_dir_require_force(tmp_path: Path):
    out_json = tmp_path / "bundle.json"
    out_json.write_text("{}", encoding="utf-8")
    try:
        write_bundle(out_json, force=False)
    except FileExistsError:
        pass
    else:
        raise AssertionError("Expected FileExistsError for existing json file")

    out_dir = tmp_path / "outdir"
    out_dir.mkdir()
    try:
        write_bundle(out_dir, force=False)
    except FileExistsError:
        pass
    else:
        raise AssertionError("Expected FileExistsError for existing directory")


def test_atomic_bundle_failed_staging_preserves_previous_checkpoint(tmp_path, monkeypatch):
    import os

    path = write_bundle(tmp_path / "bundle.json", atomic=True)
    previous = path.read_bytes()

    def fail_sync(_):
        raise OSError("injected write failure")

    monkeypatch.setattr(os, "fsync", fail_sync)
    with pytest.raises(OSError, match="injected write failure"):
        write_bundle(path, atomic=True, force=True)
    assert path.read_bytes() == previous
    assert not list(tmp_path.glob(".incoming-*"))


def test_atomic_bundle_without_force_keeps_a_concurrent_publish(tmp_path, monkeypatch):
    link = Path.hardlink_to

    def concurrent_link(destination, staged):
        destination.write_text('{"winner": true}', encoding="utf-8")
        link(destination, staged)

    monkeypatch.setattr(Path, "hardlink_to", concurrent_link)
    path = tmp_path / "bundle.json"
    with pytest.raises(FileExistsError):
        write_bundle(path, atomic=True)
    assert json.loads(path.read_bytes()) == {"winner": True}
    assert not list(tmp_path.glob(".incoming-*"))


def test_atomic_checkpoints_are_complete_under_concurrent_reads(tmp_path):
    from concurrent.futures import ThreadPoolExecutor
    from threading import Event
    from time import sleep

    checkpoint = 0
    smonitor.configure(handlers=[], profiling_hooks=[lambda: {"checkpoint": checkpoint}])
    path = smonitor.export_bundle(tmp_path / "bundle.json", atomic=True)
    ready = Event()
    done = Event()

    def read():
        history = []
        while not done.is_set():
            value = json.loads(path.read_bytes())["report"]["profiling_meta"]["checkpoint"]
            history.append(value)
            ready.set()
        return history

    with ThreadPoolExecutor(max_workers=1) as pool:
        reader = pool.submit(read)
        try:
            assert ready.wait(timeout=3)
            for checkpoint in range(1, 17):
                for attempt in range(20):
                    try:
                        smonitor.export_bundle(path, atomic=True, force=True)
                        break
                    except PermissionError as error:
                        # Windows may refuse to replace an open file until the reader closes it.
                        if getattr(error, "winerror", None) not in (5, 32) or attempt == 19:
                            raise
                        sleep(0.005)
        finally:
            done.set()
        history = reader.result(timeout=3)
    assert history == sorted(history) and history[0] == 0
    assert json.loads(path.read_bytes())["report"]["profiling_meta"]["checkpoint"] == 16
    assert not list(tmp_path.glob(".incoming-*"))


def test_export_bundle_with_drop_flags_and_redaction(tmp_path: Path):
    (tmp_path / "_smonitor.py").write_text("SMONITOR = {}\n")
    smonitor.configure(profile="user", handlers=[], event_buffer_size=2, enabled=True)
    smonitor.emit(
        "WARNING",
        "m",
        source="x",
        code="X1",
        extra={"secret": "token"},
    )
    out = export_bundle(
        tmp_path / "bundle.json",
        config_base=tmp_path,
        force=True,
        drop_context=True,
        redact_fields=["extra.secret"],
    )
    data = json.loads(out.read_text(encoding="utf-8"))
    event = data["events"][-1]
    assert "context" not in event
    assert event["extra"]["secret"] == "***"


def test_collect_bundle_exposes_triage_summary_for_slow_signals(tmp_path: Path):
    (tmp_path / "_smonitor.py").write_text("SMONITOR = {}\n")
    manager = get_manager()
    smonitor.configure(profile="dev", handlers=[], event_buffer_size=10, enabled=True)
    manager.emit(
        "WARNING",
        "Slow signal call detected for pkg.mod.fn.",
        source="pkg.mod.fn",
        code="SMONITOR-SIGNAL-SLOW",
        category="profiling",
        tags=["api", "slow"],
        extra={"duration_ms": 50.0, "threshold_ms": 10.0, "signal_tags": ["api", "slow"]},
    )
    data = collect_bundle()
    assert data["triage"]["events_by_code"]["SMONITOR-SIGNAL-SLOW"] >= 1
    assert data["triage"]["events_by_category"]["profiling"] >= 1
    assert data["triage"]["events_by_fingerprint"]
    recent = data["triage"]["slow_signals_recent"][-1]
    assert recent["source"] == "pkg.mod.fn"
    assert recent["duration_ms"] == 50.0
    assert recent["threshold_ms"] == 10.0


def test_collect_bundle_includes_runtime_identifiers(tmp_path: Path):
    (tmp_path / "_smonitor.py").write_text("SMONITOR = {}\n")
    smonitor.configure(
        profile="user",
        handlers=[],
        event_buffer_size=10,
        enabled=True,
        run_id="run-1",
        session_id="session-1",
        correlation_id="corr-default",
    )
    data = collect_bundle()
    assert data["runtime"]["run_id"] == "run-1"
    assert data["runtime"]["session_id"] == "session-1"
    assert data["runtime"]["correlation_id"] == "corr-default"


def test_collect_bundle_exposes_coalesced_warning_summary(tmp_path: Path):
    (tmp_path / "_smonitor.py").write_text("SMONITOR = {}\n")
    manager = get_manager()
    smonitor.configure(
        profile="user",
        handlers=[],
        event_buffer_size=10,
        enabled=True,
        warning_coalesce_window_s=60.0,
    )
    manager._warning_coalesce_state.clear()
    smonitor.emit(
        "WARNING",
        "retry",
        source="pkg.mod",
        code="W1",
        extra={"resource": "181l", "caller": "pkg.mod.fn"},
    )
    smonitor.emit(
        "WARNING",
        "retry",
        source="pkg.mod",
        code="W1",
        extra={"resource": "181l", "caller": "pkg.mod.fn"},
    )
    data = collect_bundle()
    summary = data["triage"]["coalesced_warnings"][-1]
    assert summary["code"] == "W1"
    assert summary["resource"] == "181l"
    assert summary["caller"] == "pkg.mod.fn"
    assert summary["suppressed_count"] == 1

    redacted = collect_bundle(redact_fields=["extra.resource"])
    for section in (redacted["report"], redacted["triage"]):
        assert section["events_by_resource"] == {}
        assert section["most_noisy_resources"] == []
        summary = section["coalesced_warnings"][-1]
        assert summary["resource"] == "***"
        assert summary["caller"] == "pkg.mod.fn"
    assert "181l" not in json.dumps(redacted)

    omitted = collect_bundle(drop_extra=True)
    for section in (omitted["report"], omitted["triage"]):
        summary = section["coalesced_warnings"][-1]
        assert "resource" not in summary and "caller" not in summary
        assert summary["suppressed_count"] == 1
    assert collect_bundle()["triage"]["coalesced_warnings"][-1]["resource"] == "181l"


def test_collect_bundle_flushes_pending_coalesced_warning_summary_event(tmp_path: Path):
    (tmp_path / "_smonitor.py").write_text("SMONITOR = {}\n")
    manager = get_manager()
    manager._event_buffer.clear()
    smonitor.configure(
        profile="user",
        handlers=[],
        event_buffer_size=10,
        enabled=True,
        warning_coalesce_window_s=60.0,
    )
    manager._warning_coalesce_state.clear()
    manager._coalesced_warning_summaries.clear()
    smonitor.emit(
        "WARNING",
        "retry",
        source="pkg.mod",
        code="W1",
        extra={"resource": "181l", "caller": "pkg.mod.fn", "retry_attempt": 2, "retry_max": 5},
    )
    smonitor.emit(
        "WARNING",
        "retry",
        source="pkg.mod",
        code="W1",
        extra={"resource": "181l", "caller": "pkg.mod.fn", "retry_attempt": 3, "retry_max": 5},
    )

    data = collect_bundle()

    assert data["triage"]["coalesced_warnings"][-1]["retry_attempt"] == 3
    assert data["triage"]["coalesced_warnings"][-1]["retry_max"] == 5
    assert any(event.get("code") == "SMONITOR-WARNING-COALESCED" for event in data["events"])


def test_collect_bundle_exposes_duplicate_summary_artifacts(tmp_path: Path):
    (tmp_path / "_smonitor.py").write_text("SMONITOR = {}\n")
    manager = get_manager()
    smonitor.configure(
        profile="user",
        handlers=[],
        event_buffer_size=10,
        enabled=True,
        duplicate_policy="emit_summary",
    )
    manager._duplicate_state.clear()
    manager._duplicate_summaries.clear()
    smonitor.emit("WARNING", "first", source="pkg.mod", code="W1")
    smonitor.emit("WARNING", "second", source="pkg.mod", code="W1")

    data = collect_bundle()

    assert data["triage"]["duplicate_summaries"][-1]["code"] == "W1"
    assert data["triage"]["duplicate_summaries"][-1]["suppressed_count"] == 1
    assert any(event.get("code") == "SMONITOR-EVENT-DUPLICATE-SUMMARY" for event in data["events"])


def test_collect_bundle_exposes_operational_triage_rankings(tmp_path: Path):
    (tmp_path / "_smonitor.py").write_text("SMONITOR = {}\n")
    manager = get_manager()
    manager._event_buffer.clear()
    manager._timings.clear()
    manager._timeline.clear()
    smonitor.configure(
        profile="user",
        handlers=[],
        event_buffer_size=20,
        enabled=True,
        profiling=True,
        duplicate_policy="off",
    )
    smonitor.emit(
        "ERROR",
        "boom",
        source="pkg.alpha",
        code="E1",
        extra={"resource": "r1", "recommended_action": "inspect"},
    )
    smonitor.emit("WARNING", "warn", source="pkg.alpha", code="W1", extra={"resource": "r1"})
    smonitor.emit("WARNING", "warn2", source="pkg.alpha", code="W1", extra={"resource": "r1"})

    manager.record_timing("pkg.alpha.fn", 40.0, tags=["api"])
    manager.record_timing("pkg.beta.fn", 20.0, tags=["io"])

    data = collect_bundle()
    triage = data["triage"]
    assert triage["top_codes"][0]["key"] == "W1"
    assert triage["top_sources"][0]["key"] == "pkg.alpha"
    assert triage["most_noisy_resources"][0]["key"] == "r1"
    assert triage["most_expensive_entries"][0]["key"] == "pkg.alpha.fn"
    assert triage["most_expensive_tags"][0]["key"] == "api"
    assert triage["blocking_incidents"][-1]["code"] == "E1"
    assert triage["blocking_incidents"][-1]["human_summary"]["recommended_action"] == "inspect"
    assert triage["actionable_incidents"][-1]["code"] == "E1"
    assert triage["recurrent_incidents"]


def test_compare_bundles_exposes_fingerprint_and_code_deltas(tmp_path: Path):
    previous = {
        "triage": {
            "events_by_fingerprint": {"fp-a": 1, "fp-b": 2},
            "events_by_code": {"W1": 2},
            "slow_signals_recent": [{"source": "a"}],
        }
    }
    current = {
        "triage": {
            "events_by_fingerprint": {"fp-b": 3, "fp-c": 1},
            "events_by_code": {"W1": 1, "E1": 1},
            "slow_signals_recent": [{"source": "a"}, {"source": "b"}],
        }
    }
    previous_path = tmp_path / "previous.json"
    current_path = tmp_path / "current.json"
    previous_path.write_text(json.dumps(previous), encoding="utf-8")
    current_path.write_text(json.dumps(current), encoding="utf-8")

    diff = compare_bundles(current_path, previous_path)

    assert diff["new_fingerprints"] == ["fp-c"]
    assert diff["disappeared_fingerprints"] == ["fp-a"]
    assert diff["recurrent_fingerprints"] == ["fp-b"]
    assert diff["code_delta"]["E1"]["delta"] == 1
    assert diff["code_delta"]["W1"]["delta"] == -1
    assert diff["slow_signal_delta"]["delta"] == 1


def test_format_bundle_comparison_markdown_renders_summary(tmp_path: Path):
    diff = {
        "current_bundle": str(tmp_path / "current.json"),
        "previous_bundle": str(tmp_path / "previous.json"),
        "new_fingerprints": ["fp-c"],
        "disappeared_fingerprints": ["fp-a"],
        "recurrent_fingerprints": ["fp-b"],
        "code_delta": {
            "W1": {"before": 2, "after": 1, "delta": -1},
            "E1": {"before": 0, "after": 1, "delta": 1},
        },
        "slow_signal_delta": {"before": 1, "after": 2, "delta": 1},
    }

    text = format_bundle_comparison_markdown(diff)

    assert "# SMonitor Bundle Comparison" in text
    assert "`W1`: 2 -> 1 (-1)" in text
    assert "`E1`: 0 -> 1 (+1)" in text
