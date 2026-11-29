import json
from copy import deepcopy
from pathlib import Path

import pytest

import smonitor
from smonitor.bundle import export_bundle


def test_event_buffer_and_export(tmp_path: Path):
    cfg = tmp_path / "_smonitor.py"
    cfg.write_text("SMONITOR = {}\n")
    smonitor.configure(profile="user", level="INFO", handlers=[], event_buffer_size=2, enabled=True)
    smonitor.emit("INFO", "a", source="x", code="X1")
    smonitor.emit("INFO", "b", source="x", code="X2")
    smonitor.emit("INFO", "c", source="x", code="X3")

    out = export_bundle(tmp_path / "bundle.json", config_base=tmp_path, force=True)
    data = json.loads(out.read_text())
    assert data["events"][-1]["message"] == "c"
    assert len(data["events"]) == 2


def test_event_buffer_resize_trims_history_and_bundle_immediately():
    manager = smonitor.configure(
        profile="user", level="INFO", handlers=[], event_buffer_size=4, enabled=True
    )
    for message in ("a", "b", "c", "d"):
        smonitor.emit("INFO", message)

    manager.configure(event_buffer_size=2)
    assert [event["message"] for event in manager.recent_events()] == ["c", "d"]
    assert [event["message"] for event in smonitor.collect_bundle()["events"]] == ["c", "d"]

    smonitor.emit("INFO", "e")
    assert [event["message"] for event in manager.recent_events()] == ["d", "e"]
    assert [event["message"] for event in manager.recent_events(1)] == ["e"]
    manager.configure(event_buffer_size=0)
    assert manager.recent_events() == []
    smonitor.emit("INFO", "not retained")
    manager.configure(event_buffer_size=3)
    assert manager.recent_events() == []
    smonitor.emit("INFO", "new")
    assert [event["message"] for event in manager.recent_events()] == ["new"]
    manager.configure(event_buffer_size=10**30)
    assert [event["message"] for event in manager.recent_events(10**30)] == ["new"]


@pytest.mark.parametrize("clear", [False, True])
def test_event_buffer_reconfiguration_during_event_copy(clear):
    manager = smonitor.configure(profile="user", handlers=[], event_buffer_size=4)

    class ResizeDuringCopy:
        def __deepcopy__(self, memo):
            if clear:
                manager.configure(handlers=[], event_buffer_size=0)
            manager.configure(handlers=[], event_buffer_size=2)
            manager.emit("WARNING", "recorded after reconfiguration", code="FRESH")
            return "copied"

    manager.emit(
        "WARNING", "copy started earlier", code="OUTER", extra={"value": ResizeDuringCopy()}
    )

    expected = ["FRESH"] if clear else ["FRESH", "OUTER"]
    assert [event["code"] for event in manager.recent_events()] == expected


@pytest.mark.parametrize("as_bundle", [False, True])
def test_report_and_bundle_use_one_event_snapshot_when_a_hook_emits(as_bundle):
    manager = smonitor.configure(profile="user", handlers=[], event_buffer_size=2)
    manager.emit("WARNING", "retained before the report", code="BEFORE")

    def collect_profiling_data():
        manager.emit("WARNING", "emitted by the profiling hook", code="HOOK")
        return {"hook_ran": True}

    manager.configure(handlers=[], profiling_hooks=[collect_profiling_data])
    if as_bundle:
        bundle = smonitor.collect_bundle()
        report = bundle["report"]
        assert [event["code"] for event in bundle["events"]] == ["BEFORE"]
        assert bundle["triage"]["events_by_code"] == {"BEFORE": 1}
    else:
        report = manager.report()

    assert report["events_buffered"] == 1
    assert report["events_by_code"] == {"BEFORE": 1}
    assert report["profiling_meta"] == {"hook_ran": True}
    assert [event["code"] for event in manager.recent_events()] == ["BEFORE", "HOOK"]


def test_bundle_serializes_immutable_config_containers_as_json_arrays(tmp_path: Path):
    cfg = tmp_path / "_smonitor.py"
    cfg.write_text("SMONITOR = {}\n")
    smonitor.configure(
        profile="user",
        handlers=[],
        silence=["pkg"],
        profiling_hooks=[],
    )

    out = export_bundle(tmp_path / "bundle.json", config_base=tmp_path, force=True)
    data = json.loads(out.read_text())
    assert data["config"]["silence"] == ["pkg"]
    assert data["config"]["profiling_hooks"] == []


@pytest.mark.parametrize("destination", ["support.json", "support"])
def test_bundle_serializes_non_json_diagnostic_values_after_redaction(tmp_path, destination):
    class DiagnosticQuantity:
        def __init__(self, text):
            self.text = text

        def __str__(self):
            return self.text

    manager = smonitor.configure(profile="agent", handlers=[], event_buffer_size=4, enabled=True)
    manager.emit(
        "ERROR",
        "A controlled incident",
        code="DEMO-E001",
        extra={
            "value": DiagnosticQuantity("8 picosecond"),
            "private": DiagnosticQuantity("secret"),
        },
    )

    path = export_bundle(tmp_path / destination, redact_fields=["extra.private"])
    if path.is_dir():
        bundle = json.loads((path / "bundle.json").read_text(encoding="utf-8"))
        events = [
            json.loads(line)
            for line in (path / "events.jsonl").read_text(encoding="utf-8").splitlines()
        ]
    else:
        bundle = json.loads(path.read_text(encoding="utf-8"))
        events = bundle["events"]

    assert len(events) == 1
    for event in (*events, *bundle["report"]["blocking_incidents"]):
        assert event["extra"]["value"] == "8 picosecond"
        assert event["extra"]["private"] == "***"
    assert isinstance(manager.recent_events()[0]["extra"]["value"], DiagnosticQuantity)


def test_bundle_redaction(tmp_path: Path):
    cfg = tmp_path / "_smonitor.py"
    cfg.write_text("SMONITOR = {}\n")
    smonitor.configure(profile="user", handlers=[], event_buffer_size=1, enabled=True)
    smonitor.emit("INFO", "a", source="x", code="X1", extra={"password": "secret"})
    out = export_bundle(
        tmp_path / "bundle.json",
        config_base=tmp_path,
        force=True,
        redact_fields=["extra.password"],
    )
    text = out.read_text()
    assert "secret" not in text


def test_bundle_redaction_nested_extra_path(tmp_path: Path):
    cfg = tmp_path / "_smonitor.py"
    cfg.write_text("SMONITOR = {}\n")
    smonitor.configure(profile="user", level="INFO", handlers=[], event_buffer_size=1, enabled=True)
    smonitor.emit(
        "WARNING",
        "a",
        source="x",
        code="X1",
        extra={"session": {"user": "alice"}, "library": "demo"},
    )
    out = export_bundle(
        tmp_path / "bundle.json",
        config_base=tmp_path,
        force=True,
        redact_fields=["extra.session.user"],
    )
    data = json.loads(out.read_text())
    event = data["events"][-1]
    assert event["extra"]["session"]["user"] == "***"
    assert event["extra"]["library"] == "demo"


@pytest.mark.parametrize("include_events", [True, False])
def test_bundle_omits_event_fields_from_incident_projections(include_events):
    manager = smonitor.configure(
        profile="user", level="WARNING", handlers=[], event_buffer_size=5, enabled=True
    )

    @smonitor.signal(extra_factory=lambda *_: {"frame_label": "synthetic-frame-value"})
    def emit_incident():
        manager.emit(
            "ERROR",
            "A controlled incident",
            code="DEMO-E001",
            extra={
                "resource": "synthetic-resource-value",
                "recommended_action": "synthetic-action-value",
            },
        )

    emit_incident()
    original = deepcopy(manager.recent_events())
    assert original[0]["context"]["frames"][0]["extra"]["frame_label"] == "synthetic-frame-value"

    bundle = smonitor.collect_bundle(
        drop_extra=True, drop_context=True, include_events=include_events
    )

    for summary in (bundle["report"], bundle["triage"]):
        for key in ("blocking_incidents", "actionable_incidents"):
            (incident,) = summary[key]
            assert incident["code"] == "DEMO-E001"
            assert "extra" not in incident and "context" not in incident
            assert incident["human_summary"]["recommended_action"] is None
    serialized = json.dumps(bundle)
    for marker in ("synthetic-frame-value", "synthetic-resource-value", "synthetic-action-value"):
        assert marker not in serialized
    assert manager.recent_events() == original


@pytest.mark.parametrize("destination", ["support.json", "support"])
def test_bundle_redaction_is_consistent_and_leaves_retained_events_intact(tmp_path, destination):
    manager = smonitor.configure(
        profile="user", level="WARNING", handlers=[], event_buffer_size=5, enabled=True
    )
    manager.emit(
        "ERROR",
        "A controlled incident",
        code="DEMO-E001",
        extra={
            "session": {"user": "synthetic-user-value"},
            "recommended_action": "synthetic-action-value",
        },
    )
    original = deepcopy(manager.recent_events())
    fields = ["extra.session.user", "extra.recommended_action"]

    path = export_bundle(tmp_path / destination, redact_fields=iter(fields))

    if path.is_dir():
        bundle = json.loads((path / "bundle.json").read_text(encoding="utf-8"))
        events = [
            json.loads(line)
            for line in (path / "events.jsonl").read_text(encoding="utf-8").splitlines()
        ]
    else:
        bundle = json.loads(path.read_text(encoding="utf-8"))
        events = bundle["events"]
    assert bundle["redactions"]["redact_fields"] == fields
    copies = [
        *events,
        *bundle["report"]["blocking_incidents"],
        *bundle["triage"]["actionable_incidents"],
    ]
    assert all(event["extra"]["session"]["user"] == "***" for event in copies)
    assert all(event["human_summary"]["recommended_action"] == "***" for event in copies)
    assert manager.recent_events() == original
    assert smonitor.collect_bundle()["events"] == original
