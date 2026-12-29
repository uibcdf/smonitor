"""Event-field omissions must survive aggregation and comparison."""

import json

import pytest

import smonitor


@pytest.fixture
def repeated_incident():
    manager = smonitor.configure(handlers=[], event_buffer_size=4)
    for _ in range(2):
        manager.emit(
            "ERROR",
            "demo",
            source="lab.source_marker",
            code="X-CODE-MARKER",
            category="demo_category_marker",
            extra={"resource": "lab.resource_marker", "recommended_action": "inspect"},
        )
    return manager


@pytest.mark.parametrize("destination", ["support.json", "support"])
@pytest.mark.parametrize("include_events", [True, False])
def test_redacted_event_labels_are_absent_from_raw_exports(
    repeated_incident, tmp_path, destination, include_events
):
    manager = repeated_incident
    original = manager.report()
    fields = ["source", "code", "category", "extra.resource"]
    path = smonitor.export_bundle(
        tmp_path / destination, include_events=include_events, redact_fields=iter(fields)
    )
    files = list(path.iterdir()) if path.is_dir() else [path]
    for file in files:
        raw = file.read_text(encoding="utf-8")
        for marker in (
            "lab.source_marker",
            "X-CODE-MARKER",
            "demo_category_marker",
            "lab.resource_marker",
        ):
            assert marker not in raw
    bundle = json.loads((path / "bundle.json" if path.is_dir() else path).read_text())
    assert bundle["report"]["events_buffered"] == 2
    assert bundle["redactions"]["redact_fields"] == fields
    for section in (bundle["report"], bundle["triage"]):
        for field in ("source", "category", "code", "resource"):
            assert section[f"events_by_{field}"] == {}
        assert (
            section["top_codes"] == section["top_sources"] == section["most_noisy_resources"] == []
        )
        assert section["events_by_fingerprint"] == original["events_by_fingerprint"]
        for key in ("top_fingerprints", "recurrent_incidents"):
            assert section[key] == [{**original[key][0], "code": "***"}]
    assert manager.report() == original


def test_redacting_fingerprint_preserves_other_dimensions(repeated_incident):
    original = repeated_incident.report()
    bundle = smonitor.collect_bundle(redact_fields=["fingerprint"])
    assert next(iter(original["events_by_fingerprint"])) not in json.dumps(bundle)
    for section in (bundle["report"], bundle["triage"]):
        assert section["events_by_fingerprint"] == {}
        assert section["top_fingerprints"] == section["recurrent_incidents"] == []
        for key in ("events_by_code", "events_by_category", "top_sources", "top_codes"):
            assert section[key] == original[key]


@pytest.mark.parametrize("tag_path", ["tags", "extra.signal_tags"])
def test_source_and_tag_omissions_cover_slow_signal_projections_only(tag_path):
    manager = smonitor.configure(handlers=[], event_buffer_size=1)
    manager.emit(
        "WARNING",
        "demo",
        code="SMONITOR-SIGNAL-SLOW",
        source="lab.source_marker",
        tags=["synthetic-tag"],
        extra={"duration_ms": 100, "signal_tags": ["synthetic-tag"]},
    )
    bundle = smonitor.collect_bundle(redact_fields=["source", tag_path])
    for section in (bundle["report"], bundle["triage"]):
        (slow,) = section["slow_signals_recent"]
        assert slow["source"] == slow["signal_tags"] == "***"
        assert slow["duration_ms"] == 100
        assert section["events_by_code"] == {"SMONITOR-SIGNAL-SLOW": 1}
    assert "lab.source_marker" not in json.dumps(bundle)
    assert "synthetic-tag" not in json.dumps(bundle)


@pytest.mark.parametrize(
    "options", [{"duplicate_policy": "emit_summary"}, {"warning_coalesce_window_s": 60}]
)
def test_deferred_summary_events_mask_the_original_fields(options):
    manager = smonitor.configure(handlers=[], event_buffer_size=6, **options)
    for _ in range(2):
        manager.emit("WARNING", "sample-message", source="demo.source", code="T-EXAMPLE")
    bundle = smonitor.collect_bundle(redact_fields=["source", "code", "message", "fingerprint"])
    assert len(bundle["events"]) == 2
    summary = bundle["events"][-1]["extra"]
    for key in ("code", "source", "last_message"):
        assert summary[key] == "***"
    original = manager.recent_events()[0]
    for key in ("code", "source", "message", "fingerprint"):
        assert original[key] not in json.dumps(bundle)
    assert summary["suppressed_count"] == 1


@pytest.mark.parametrize("field", ["code", "fingerprint"])
@pytest.mark.parametrize("reverse", [True, False])
def test_comparison_respects_either_input_even_for_legacy_counts(
    repeated_incident, tmp_path, field, reverse
):
    bundle = smonitor.collect_bundle()
    clear = tmp_path / "clear.json"
    hidden = tmp_path / "hidden.json"
    clear.write_text(json.dumps(bundle))
    bundle["redactions"]["redact_fields"] = [field]
    hidden.write_text(json.dumps(bundle))
    diff = smonitor.compare_bundles(*((clear, hidden) if reverse else (hidden, clear)))
    assert diff["redacted_fields"] == [field]
    assert diff[f"{field}_delta"] == {}
    if field == "fingerprint":
        assert diff["code_delta"]
        assert not any(diff[f"{kind}_fingerprints"] for kind in ("new", "disappeared", "recurrent"))
    else:
        assert diff["fingerprint_delta"]
    marker = bundle["events"][0][field]
    markdown = smonitor.format_bundle_comparison_markdown(diff)
    assert marker not in json.dumps(diff) + markdown
    assert "redacted" in markdown
    if field == "code":
        assert "no code-count changes" not in markdown
