import json

import smonitor
from smonitor.handlers import JsonHandler


def test_routed_identity_matches_direct_delivery_in_json_and_bundle(tmp_path):
    path = tmp_path / "events.jsonl"
    manager = smonitor.configure(
        handlers=[JsonHandler(path)],
        event_buffer_size=10,
        codes={"DEMO-A": {"message": "Original"}, "DEMO-B": {"message": "Routed"}},
        routes=[
            {"when": {"code": "DEMO-A"}, "transform": {"code": "DEMO-B", "message": "Routed"}},
            {"when": {"code": "DEMO-B"}, "set": {"level": "ERROR", "source": "target"}},
            {"set_extra": {"operation": "read", "hint": "retry"}},
        ],
    )
    routed = manager.emit("WARNING", "", code="DEMO-A", source="sample")
    manager.configure(routes=[])
    original = manager.emit("WARNING", "", code="DEMO-A", source="sample")
    direct = manager.emit(
        "ERROR",
        "Routed",
        code="DEMO-B",
        source="target",
        extra={"operation": "read", "hint": "retry"},
    )
    assert routed["fingerprint"] == direct["fingerprint"] != original["fingerprint"]
    assert routed["human_summary"] == direct["human_summary"]
    normalized = json.loads(path.read_text().splitlines()[0])["normalized"]
    bundle = smonitor.collect_bundle()
    for stored in (normalized, bundle["events"][0], manager.recent_events()[0]):
        assert stored["fingerprint"] == direct["fingerprint"]
        assert stored["human_summary"] == direct["human_summary"]
    assert bundle["report"]["recurrent_incidents"] == [
        {"key": direct["fingerprint"], "code": "DEMO-B", "count": 2}
    ]


def test_route_removal_clears_summary_and_preserves_explicit_drops():
    manager = smonitor.configure(
        handlers=[],
        routes=[{"rename": {"source": "previous"}, "drop_fields": ["message", "extra"]}],
    )
    event = manager.emit("WARNING", "old text", source="old source", extra={"hint": "old hint"})
    assert event["human_summary"]["source"] is None
    assert event["human_summary"]["message"] is None
    assert event["human_summary"]["hint"] is None
    manager.configure(
        routes=[{"set": {"code": "B"}, "drop_fields": ["fingerprint", "human_summary"]}]
    )
    event = manager.emit("WARNING", "old text")
    assert "fingerprint" not in event and "human_summary" not in event
