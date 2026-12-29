import json
import subprocess
import sys
from html import escape

import pytest

import smonitor
from smonitor import cli
from smonitor.bundle import write_bundle
from smonitor.core import manager as manager_module


@pytest.fixture
def recorded_events(tmp_path):
    manager = smonitor.configure(
        config_path=tmp_path,
        profile="user",
        handlers=[],
        level="INFO",
        event_buffer_size=10,
        codes={
            "DEMO-W001": {
                "message": "Selection warning",
                "user_hint": "Inspect <selector> & retry.",
            },
            "DEMO-E001": {"message": "An error occurred", "user_hint": "Check the saved inputs."},
        },
    )
    manager.emit(
        "WARNING",
        "First <b>selection</b>",
        code="DEMO-W001",
        source='demo."selection"',
        extra={"private": "unused-payload-marker"},
    )
    manager.emit("WARNING", "Second selection", code="DEMO-W001", source='demo."selection"')
    manager.emit("ERROR", "", code="DEMO-E001", source="demo.io")
    manager.emit("INFO", "Uncoded status", source="demo.log")


def _run_render(monkeypatch, bundle, output, *options):
    monkeypatch.setattr(
        sys, "argv", ["smonitor", "render", str(bundle), "--out", str(output), *options]
    )
    return cli.main()


def test_render_rich_bundle_orders_rows_and_groups_fingerprints(
    tmp_path, recorded_events, monkeypatch, capsys
):
    bundle = write_bundle(
        tmp_path / "bundle.json", project_config={"private": "unused-config-marker"}
    )
    data = json.loads(bundle.read_text(encoding="utf-8"))
    for event, timestamp in zip(
        data["events"],
        ("2026-10-31T23:59:00-06:00", "2026-11-01T05:30:00Z", "2026-11-01T05:40:00", None),
        strict=True,
    ):
        event["timestamp"] = timestamp
    bundle.write_text(json.dumps(data), encoding="utf-8")
    output = tmp_path / "report.html"

    assert _run_render(monkeypatch, bundle, output) == 0
    assert capsys.readouterr().out.strip() == str(output)
    page = output.read_text(encoding="utf-8")
    incidents, timeline = page.split('id="timeline"')
    assert page.startswith("<!doctype html>")
    assert "<dt>Warnings</dt><dd>2</dd>" in page
    assert "<dt>Errors</dt><dd>1</dd>" in page
    assert "<dt>Retained events</dt><dd>4</dd>" in page
    assert "<dt>Exported rows</dt><dd>4</dd>" in page
    assert incidents.count(data["events"][0]["fingerprint"]) == 1
    assert "<td>2</td><td>2</td>" in incidents
    assert "demo.log" not in incidents
    assert escape('demo."selection"') in incidents
    assert escape("Inspect <selector> & retry.") in incidents
    assert "<b>selection</b>" not in page
    assert "unused-payload-marker" not in page
    assert "unused-config-marker" not in page
    assert timeline.index("Second selection") < timeline.index("An error occurred")
    assert timeline.index("An error occurred") < timeline.index(escape("First <b>selection</b>"))
    assert timeline.index(escape("First <b>selection</b>")) < timeline.index("Uncoded status")


@pytest.mark.parametrize("include_events", [True, False])
def test_render_preserves_retained_coverage_for_limited_and_summary_only_exports(
    tmp_path, recorded_events, monkeypatch, include_events
):
    bundle = write_bundle(tmp_path / "bundle.json", max_events=1, include_events=include_events)
    output = tmp_path / "report.html"

    assert _run_render(monkeypatch, bundle, output) == 0
    page = output.read_text(encoding="utf-8")
    incidents, timeline = page.split('id="timeline"')
    assert "<dt>Retained events</dt><dd>4</dd>" in page
    assert f"<dt>Exported rows</dt><dd>{int(include_events)}</dd>" in page
    assert "<td>2</td><td>0</td>" in incidents
    assert "Check the saved inputs." in incidents
    assert ("Uncoded status" in timeline) == include_events
    assert ("No exported event rows available." in timeline) == (not include_events)
    assert "Second selection" not in timeline


@pytest.mark.parametrize(
    ("include_events", "mask_fingerprint"), [(True, False), (True, True), (False, False)]
)
def test_render_uses_redacted_values_instead_of_raw_aggregate_labels(
    tmp_path, recorded_events, monkeypatch, include_events, mask_fingerprint
):
    fingerprint = smonitor.get_manager().recent_events()[0]["fingerprint"]
    fields = ["code", "source", "message", "extra.hint"]
    if mask_fingerprint:
        fields.append("fingerprint")
    bundle = write_bundle(
        tmp_path / "bundle.json", include_events=include_events, redact_fields=fields
    )
    output = tmp_path / "redacted.html"

    assert _run_render(monkeypatch, bundle, output) == 0
    page = output.read_text(encoding="utf-8")
    assert "***" in page
    assert (fingerprint in page) == (not mask_fingerprint)
    for original in (
        "DEMO-W001",
        "DEMO-E001",
        escape('demo."selection"'),
        "An error occurred",
        "Check the saved inputs.",
    ):
        assert original not in page


def test_render_directory_export_reads_explicit_event_file_only(
    tmp_path, recorded_events, monkeypatch
):
    directory = write_bundle(tmp_path / "bundle", max_events=1)
    bundle = directory / "bundle.json"
    events = directory / "events.jsonl"
    summary = tmp_path / "summary.html"
    full = tmp_path / "with-rows.html"

    def unexpected_config(*args):
        pytest.fail("Rendering tried to load project configuration")

    monkeypatch.setattr(cli, "load_project_config", unexpected_config)
    assert _run_render(monkeypatch, bundle, summary) == 0
    assert "<dt>Exported rows</dt><dd>0</dd>" in summary.read_text(encoding="utf-8")
    assert _run_render(monkeypatch, bundle, full, "--events", str(events)) == 0
    page = full.read_text(encoding="utf-8")
    assert "<dt>Retained events</dt><dd>4</dd>" in page
    assert "<dt>Exported rows</dt><dd>1</dd>" in page
    assert "Uncoded status" in page


@pytest.fixture
def guidance_file(tmp_path):
    rule = {
        "code": "DEMO-E001",
        "source": "demo.contacts",
        "argument": "threshold",
        "action": "Use the distance approved in the <protocol> & rerun.",
        "documentation": "https://example.org/contacts?a=1&b=2",
    }
    path = tmp_path / "guidance.json"
    path.write_text(json.dumps([rule]), encoding="utf-8")
    return path, rule


def _run_guidance(monkeypatch, bundle, rules, *options):
    monkeypatch.setattr(
        sys, "argv", ["smonitor", "guidance", str(bundle), "--rules", str(rules), *options]
    )
    return cli.main()


@pytest.mark.parametrize("include_events", [True, False])
def test_render_guidance_matches_once_from_rows_or_incident_samples(
    tmp_path, monkeypatch, capsys, guidance_file, include_events
):
    guide, rule = guidance_file
    manager = smonitor.configure(profile="user", handlers=[], event_buffer_size=8)
    for _ in range(2):
        manager.emit(
            "ERROR",
            "Invalid cutoff",
            code=rule["code"],
            source=rule["source"],
            extra={"argument": rule["argument"]},
        )
    bundle = write_bundle(tmp_path / "bundle.json", include_events=include_events)
    plain = tmp_path / "plain.html"
    guided = tmp_path / "guided.html"

    assert _run_render(monkeypatch, bundle, plain) == 0
    assert "Diagnostic guidance" not in plain.read_text(encoding="utf-8")
    assert _run_render(monkeypatch, bundle, guided, "--guidance", str(guide)) == 0
    page = guided.read_text(encoding="utf-8")
    assert 'id="guidance">Diagnostic guidance' in page
    assert page.count(escape(rule["action"])) == 1
    assert rule["action"] not in page
    assert f'href="{escape(rule["documentation"])}" rel="noreferrer"' in page
    capsys.readouterr()

    assert _run_guidance(monkeypatch, bundle, guide) == 0
    response = capsys.readouterr()
    result = json.loads(response.out)
    assert result["schema"] == "smonitor.bundle-guidance@1"
    assert result["matches"] == [rule]
    assert result["coverage"] == {
        "event_rows": 2 if include_events else 0,
        "incident_samples": 2,
        "visible_selectors": 4 if include_events else 2,
    }
    assert "Invalid cutoff" not in response.out and response.err == ""


def test_guidance_json_respects_sidecar_opt_in_and_bundle_redactions(
    tmp_path, monkeypatch, capsys, guidance_file
):
    guide, rule = guidance_file
    manager = smonitor.configure(profile="user", handlers=[], event_buffer_size=8)
    manager.emit(
        "WARNING",
        "Private warning details",
        code=rule["code"],
        source=rule["source"],
        extra={"argument": rule["argument"], "value": "private value"},
    )
    directory = write_bundle(tmp_path / "run")
    bundle = directory / "bundle.json"
    events = directory / "events.jsonl"

    assert _run_guidance(monkeypatch, bundle, guide) == 0
    summary = json.loads(capsys.readouterr().out)
    assert summary["matches"] == []
    assert summary["coverage"] == {"event_rows": 0, "incident_samples": 0, "visible_selectors": 0}

    assert _run_guidance(monkeypatch, bundle, guide, "--events", str(events)) == 0
    response = capsys.readouterr()
    assert json.loads(response.out)["matches"] == [rule]
    assert "Private warning details" not in response.out and "private value" not in response.out

    masked = json.loads(bundle.read_text(encoding="utf-8"))
    masked.setdefault("redactions", {})["redact_fields"] = ["extra.argument"]
    bundle.write_text(json.dumps(masked), encoding="utf-8")

    assert _run_guidance(monkeypatch, bundle, guide, "--events", str(events)) == 0
    redacted = json.loads(capsys.readouterr().out)
    assert redacted["matches"] == []
    assert redacted["coverage"] == {"event_rows": 1, "incident_samples": 0, "visible_selectors": 0}


def test_guidance_can_scope_mixed_attempts_in_events_and_samples(
    tmp_path, monkeypatch, capsys, guidance_file
):
    from smonitor.guidance import evaluate_bundle_guidance

    guide, rule = guidance_file
    manager = smonitor.configure(profile="user", handlers=[], event_buffer_size=8)
    for attempt, argument in (("failed-attempt", rule["argument"]), ("new-attempt", "selection")):
        manager.emit(
            "ERROR",
            "Invalid input",
            code=rule["code"],
            source=rule["source"],
            correlation_id=attempt,
            extra={"argument": argument},
        )
    bundle = write_bundle(tmp_path / "mixed.json")
    previous = evaluate_bundle_guidance(bundle, guide, correlation_id="failed-attempt")
    assert previous["matches"] == [rule]
    assert "failed-attempt" not in json.dumps(previous)
    assert previous["coverage"] == {
        "scope": "correlation_id",
        "event_rows": 1,
        "incident_samples": 1,
        "visible_selectors": 2,
    }

    assert _run_guidance(monkeypatch, bundle, guide, "--correlation-id", "new-attempt") == 0
    current = json.loads(capsys.readouterr().out)
    assert current["matches"] == []
    assert current["coverage"] == previous["coverage"]
    assert evaluate_bundle_guidance(bundle, guide)["matches"] == [rule]

    redacted = write_bundle(tmp_path / "redacted.json", redact_fields=["correlation_id"])
    masked = evaluate_bundle_guidance(redacted, guide, correlation_id="failed-attempt")
    assert masked["matches"] == []
    assert masked["coverage"] == {
        "scope": "correlation_id",
        "event_rows": 0,
        "incident_samples": 0,
        "visible_selectors": 0,
    }
    assert _run_guidance(monkeypatch, redacted, guide, "--correlation-id", "***") == 2
    response = capsys.readouterr()
    assert "SMONITOR-BUNDLE-GUIDANCE-CORRELATION" in response.err and response.out == ""


@pytest.mark.parametrize(
    ("options", "schema"),
    [
        ([], "smonitor.bundle-guidance@1"),
        (
            ["--previous-correlation-id", "old", "--correlation-id", "new"],
            "smonitor.attempt-guidance@1",
        ),
    ],
)
def test_guidance_command_uses_rich_bundle_without_importing_html(
    tmp_path, guidance_file, options, schema
):
    guide, _ = guidance_file
    bundle = write_bundle(tmp_path / "bundle.json")
    result = subprocess.run(
        [
            sys.executable,
            "-c",
            "import sys; from smonitor.cli import main; status = main(); "
            "assert not any(name.startswith('smonitor._html_') for name in sys.modules); "
            "raise SystemExit(status)",
            "guidance",
            str(bundle),
            "--rules",
            str(guide),
            *options,
        ],
        capture_output=True,
        text=True,
    )
    assert result.returncode == 0, result.stderr
    data = json.loads(result.stdout)
    assert data["schema"] == schema
    assert data["matches"] == []


@pytest.mark.parametrize("redact", [None, "code", "source", "extra", "extra.argument"])
def test_comparison_guidance_requires_full_visible_match_for_each_run(
    tmp_path, monkeypatch, guidance_file, redact
):
    guide, rule = guidance_file
    manager = smonitor.configure(profile="user", handlers=[], event_buffer_size=8)
    manager.emit(
        "ERROR",
        "Original error",
        code=rule["code"],
        source=rule["source"],
        extra={"argument": rule["argument"]},
    )
    previous = write_bundle(tmp_path / "previous.json")
    manager.configure(event_buffer_size=0)
    manager.configure(event_buffer_size=8)
    for code, source, argument in (
        ("DEMO-E002", rule["source"], rule["argument"]),
        (rule["code"], "demo.other", rule["argument"]),
        (rule["code"], rule["source"], "selection"),
        (rule["code"], rule["source"], ["invalid argument field"]),
    ):
        manager.emit("ERROR", "Other error", code=code, source=source, extra={"argument": argument})
    current = write_bundle(tmp_path / "current.json", redact_fields=[redact] if redact else None)
    output = tmp_path / "compare.html"

    assert (
        _run_render(
            monkeypatch, current, output, "--previous", str(previous), "--guidance", str(guide)
        )
        == 0
    )
    page = output.read_text(encoding="utf-8")
    assert "#current-guidance" not in page
    if redact:
        assert "Diagnostic guidance" not in page
        assert escape(rule["action"]) not in page
    else:
        assert 'href="#previous-guidance"' in page
        assert 'id="previous-guidance">Diagnostic guidance' in page
        assert page.count(escape(rule["action"])) == 1


def test_shared_snapshot_guidance_cannot_match_an_aggregate_code(
    tmp_path, monkeypatch, capsys, guidance_file
):
    from smonitor._sentinel_snapshot import prepare_snapshot

    guide, rule = guidance_file
    manager = smonitor.configure(profile="user", handlers=[], event_buffer_size=8)
    manager.emit(
        "ERROR",
        "Invalid cutoff",
        code=rule["code"],
        source=rule["source"],
        extra={"argument": rule["argument"]},
    )
    bundle = write_bundle(tmp_path / "bundle.json")
    shared = prepare_snapshot(bundle, tmp_path / "snapshot.json", allowed_codes=[rule["code"]])
    output = tmp_path / "shared.html"

    assert _run_render(monkeypatch, shared, output, "--guidance", str(guide)) == 0
    page = output.read_text(encoding="utf-8")
    assert "Shared diagnostic counts" in page and rule["code"] in page
    assert "Diagnostic guidance" not in page and escape(rule["action"]) not in page
    capsys.readouterr()
    identity = smonitor.export_identity_bundle(tmp_path / "identity.json")
    for path in (shared, identity, tmp_path / "missing.json"):
        assert _run_guidance(monkeypatch, path, guide) == 2
        response = capsys.readouterr()
        assert "SMONITOR-BUNDLE-GUIDANCE-INPUT" in response.err and response.out == ""


@pytest.mark.parametrize(
    "invalid",
    [
        "malformed",
        "missing",
        "duplicate",
        "unknown field",
        "redacted code",
        "http://example.org",
        "javascript:alert(1)",
        "https://[bad]",
    ],
)
def test_render_rejects_invalid_local_guidance(
    tmp_path, monkeypatch, capsys, guidance_file, invalid
):
    guide, rule = guidance_file
    if invalid == "missing":
        guide.unlink()
    elif invalid == "malformed":
        guide.write_text("{", encoding="utf-8")
    else:
        records = {
            "duplicate": [rule, rule],
            "unknown field": [{**rule, "private": "untrusted payload"}],
            "redacted code": [{**rule, "code": "***"}],
        }.get(invalid, [{**rule, "documentation": invalid}])
        guide.write_text(json.dumps(records), encoding="utf-8")
    bundle = write_bundle(tmp_path / "bundle.json")
    output = tmp_path / "report.html"

    assert _run_render(monkeypatch, bundle, output, "--guidance", str(guide)) == 2
    error = capsys.readouterr().err
    assert "SMONITOR-BUNDLE-GUIDANCE-INVALID" in error
    assert "untrusted payload" not in error
    assert not output.exists()


@pytest.mark.parametrize("contents", ["{", "[]", '{"report": {}, "events": [42]}', None])
def test_render_rejects_invalid_or_identity_bundles(tmp_path, monkeypatch, capsys, contents):
    bundle = tmp_path / "bundle.json"
    if contents is None:
        smonitor.export_identity_bundle(bundle)
    else:
        bundle.write_text(contents, encoding="utf-8")
    output = tmp_path / "report.html"

    assert _run_render(monkeypatch, bundle, output) == 2
    assert "SMONITOR-BUNDLE-RENDER-INVALID" in capsys.readouterr().err
    assert not output.exists()


def test_render_rejects_invalid_event_file(tmp_path, monkeypatch, capsys):
    bundle = write_bundle(tmp_path / "bundle.json")
    events = tmp_path / "events.jsonl"
    events.write_text('{}\n"irrelevant private text"\n', encoding="utf-8")
    output = tmp_path / "report.html"

    assert _run_render(monkeypatch, bundle, output, "--events", str(events)) == 2
    error = capsys.readouterr().err
    assert "SMONITOR-BUNDLE-RENDER-INVALID" in error
    assert "irrelevant private text" not in error
    assert not output.exists()


def test_render_preserves_existing_output(tmp_path, monkeypatch, capsys):
    bundle = write_bundle(tmp_path / "bundle.json")
    original = bundle.read_bytes()

    assert _run_render(monkeypatch, bundle, bundle) == 2
    assert "SMONITOR-BUNDLE-RENDER-EXISTS" in capsys.readouterr().err
    assert bundle.read_bytes() == original


def test_importing_cli_leaves_renderer_unloaded():
    result = subprocess.run(
        [
            sys.executable,
            "-c",
            "import sys, smonitor.cli; "
            "assert not {'smonitor.guidance', 'smonitor._bundle_input', "
            "'smonitor._html_report', 'smonitor._html_history', 'smonitor._profiling_comparison', "
            "'smonitor._profiling_policy', "
            "'smonitor._html_index', 'smonitor._html_server'} & sys.modules.keys()",
        ],
        capture_output=True,
        text=True,
    )
    assert result.returncode == 0, result.stderr


def _snapshot(monkeypatch, path, codes, timings, **export_options):
    manager = manager_module.Manager()
    monkeypatch.setattr(manager_module, "_manager_singleton", manager)
    manager.configure(profile="user", level="INFO", handlers=[], event_buffer_size=20)
    for code in codes:
        manager.emit("WARNING", "Selection diagnostic", code=code, source="demo.selection")
    manager.emit("INFO", "Uncoded observation", source="demo.log")
    for entry, duration in timings:
        manager.record_timing(entry, duration)
    return write_bundle(path, **export_options)


def test_render_compares_retained_incidents_and_profiling(tmp_path, monkeypatch):
    previous = _snapshot(
        monkeypatch,
        tmp_path / "previous",
        ["DEMO-REC", "DEMO-OLD"],
        [("demo.fit", 4.0), ("demo.setup", 1.0)],
    )
    current = _snapshot(
        monkeypatch,
        tmp_path / "current.json",
        ["DEMO-REC", "DEMO-REC", "DEMO-NEW"],
        [("demo.fit", 10.0), ("demo.other", 0.5)],
        max_events=1,
    )
    output = tmp_path / "sentinel.html"
    assert (
        _run_render(
            monkeypatch,
            current,
            output,
            "--previous",
            str(previous / "bundle.json"),
            "--previous-events",
            str(previous / "events.jsonl"),
        )
        == 0
    )
    page = output.read_text(encoding="utf-8")
    comparison = page.split('id="comparison-title"')[1].split('id="profiling-title"')[0]
    timings = page.split('id="profiling-title"')[1].split('id="current-run"')[0]
    assert "<h1>Sentinel</h1>" in page
    assert '<h3 id="comparison-evidence">Comparison evidence</h3>' in comparison
    assert (
        "<tr><td>Previous</td><td>3</td><td>3</td><td>Retained fingerprint counts</td></tr>"
        in comparison
    )
    assert (
        "<tr><td>Current</td><td>4</td><td>1</td><td>Retained fingerprint counts</td></tr>"
        in comparison
    )
    assert "<dt>New</dt><dd>1</dd>" in comparison
    assert "<dt>Recurrent</dt><dd>1</dd>" in comparison
    assert "<dt>Previous only</dt><dd>1</dd>" in comparison
    assert all(code in comparison for code in ("DEMO-REC", "DEMO-OLD", "DEMO-NEW"))
    assert "demo.log" not in comparison
    assert "<td>1</td><td>2</td><td>+1</td>" in comparison
    assert timings.index("demo.fit") < timings.index("demo.other") < timings.index("demo.setup")
    assert "<td>4.000</td><td>10.000</td><td>+6.000</td>" in timings
    assert "<td>1 / 1</td>" in timings
    assert "<dt>Exported rows</dt><dd>1</dd>" in page.split('id="current-run"')[1]
    assert "<dt>Exported rows</dt><dd>3</dd>" in page.split('id="previous-run"')[1]


def test_render_comparison_applies_redaction_to_both_views(tmp_path, monkeypatch):
    previous = _snapshot(
        monkeypatch,
        tmp_path / "previous.json",
        ["PRIVATE-W001"],
        [("demo.private", 5.0)],
    )
    current = _snapshot(
        monkeypatch,
        tmp_path / "current.json",
        ["PRIVATE-W001"],
        [("demo.private", 8.0)],
        redact_fields=["code", "source", "fingerprint"],
    )
    fingerprint = json.loads(previous.read_text(encoding="utf-8"))["events"][0]["fingerprint"]
    output = tmp_path / "sentinel.html"
    assert _run_render(monkeypatch, current, output, "--previous", str(previous)) == 0
    page = output.read_text(encoding="utf-8")
    assert "Fingerprint redaction limits comparison" in page
    assert page.count("<td>Fingerprint counts redacted</td>") == 2
    assert "Source redaction hides named profiling entries" in page
    assert 'id="profiling-order"' not in page
    assert "***" in page
    for sensitive in ("PRIVATE-W001", "demo.selection", "demo.private", fingerprint):
        assert sensitive not in page


def test_profiling_comparison_can_order_by_increase_with_incomplete_pairs(tmp_path, monkeypatch):
    previous = _snapshot(
        monkeypatch,
        tmp_path / "previous.json",
        [],
        [
            ("demo.expensive", 70.0),
            *([("demo.regression", 4.0)] * 24),
            ("demo.faster", 24.0),
            ("demo.old", 6.0),
        ],
    )
    current = _snapshot(
        monkeypatch,
        tmp_path / "current.json",
        [],
        [
            ("demo.expensive", 72.0),
            ("demo.new", 40.0),
            *([("demo.regression", 15.0)] * 24),
            ("demo.faster", 7.0),
        ],
    )
    output = tmp_path / "comparison.html"
    assert _run_render(monkeypatch, current, output, "--previous", str(previous)) == 0
    page = output.read_text(encoding="utf-8")
    timings = page.split('id="profiling-title"', 1)[1].split('id="current-run"', 1)[0]
    assert '<option value="increase">Largest P95 increase</option>' in timings
    assert 'data-increase-order="2 0 3 1 4"' in timings
    assert (
        "<td>4.000</td><td>15.000</td><td>+11.000</td><td>24 / 24</td><td>24 / 24</td>"
        "<td>At least 20 samples per run</td>" in timings
    )
    assert "<td>Fewer than 20 samples</td>" in timings
    assert timings.count("<td>Unpaired P95</td>") == 2


@pytest.mark.parametrize("sample_count", [None, 2], ids=["missing", "more-than-calls"])
def test_profiling_comparison_describes_unknown_sample_counts(tmp_path, monkeypatch, sample_count):
    previous = _snapshot(monkeypatch, tmp_path / "previous.json", [], [("demo.fit", 4.0)])
    current = _snapshot(monkeypatch, tmp_path / "current.json", [], [("demo.fit", 10.0)])
    bundle = json.loads(previous.read_text(encoding="utf-8"))
    bundle["report"]["timings"]["demo.fit"]["sample_count"] = sample_count
    previous.write_text(json.dumps(bundle), encoding="utf-8")
    output = tmp_path / "comparison.html"

    assert _run_render(monkeypatch, current, output, "--previous", str(previous)) == 0

    page = output.read_text(encoding="utf-8")
    assert (
        "<td>4.000</td><td>10.000</td><td>+6.000</td><td>— / 1</td><td>1 / 1</td>"
        "<td>Sample counts unavailable</td>" in page
    )


@pytest.mark.parametrize("fingerprints", [None, {"demo": "invalid"}], ids=["missing", "invalid"])
def test_render_comparison_needs_counts_to_report_absence(tmp_path, monkeypatch, fingerprints):
    previous = tmp_path / "previous.json"
    previous.write_text(
        json.dumps({"report": {"events_by_fingerprint": fingerprints}}), encoding="utf-8"
    )
    current = _snapshot(monkeypatch, tmp_path / "current.json", ["DEMO-NEW"], [])
    output = tmp_path / "sentinel.html"
    assert _run_render(monkeypatch, current, output, "--previous", str(previous)) == 0
    page = output.read_text(encoding="utf-8")
    assert "needs retained fingerprint counts from both bundles" in page
    assert (
        "<tr><td>Previous</td><td>&mdash;</td><td>0</td><td>Fingerprint counts unavailable</td></tr>"
        in page
    )
    assert "<td>Retained fingerprint counts</td>" in page
    assert "<dt>New</dt>" not in page
    assert "DEMO-NEW" in page.split('id="current-run"')[1]


def _run_history(monkeypatch, directory, reference, output, *options):
    monkeypatch.setattr(
        sys,
        "argv",
        [
            "smonitor",
            "history",
            str(directory),
            "--reference",
            reference,
            "--out",
            str(output),
            *options,
        ],
    )
    return cli.main()


def test_sentinel_distinguishes_failed_retention_from_empty_history(tmp_path, monkeypatch):
    from threading import Lock

    manager = smonitor.configure(handlers=[], event_buffer_size=2)
    manager.emit("WARNING", "demo", extra={"value": Lock()})
    reports = tmp_path / "reports"
    write_bundle(reports / "example")
    output = tmp_path / "history"
    assert _run_history(monkeypatch, reports, "example", output) == 0
    for filename in ("index.html", "run-1.html"):
        page = (output / filename).read_text(encoding="utf-8")
        assert "<dt>Event retention failures</dt><dd>1</dd>" in page
        assert "<dt>Retained events</dt><dd>0</dd>" in page


def test_history_links_reference_regression_and_correction(tmp_path, monkeypatch, capsys):
    reports = tmp_path / "reports"
    snapshots = (
        ("reference", "2026-11-26T00:00:00+00:00", ["DEMO-W001"], 4.0),
        ("regression", "2026-11-27T02:00:00+01:00", ["DEMO-W001", "DEMO-NEW"], 12.0),
        ("correction & repeat", "2026-11-28T00:00:00Z", ["DEMO-W001"], 4.0),
    )
    for name, exported_at, codes, duration in snapshots:
        capture = _snapshot(monkeypatch, reports / name, codes, [("demo.fit", duration)])
        bundle = capture / "bundle.json"
        data = json.loads(bundle.read_text(encoding="utf-8"))
        data["generated_at"] = exported_at
        bundle.write_text(json.dumps(data), encoding="utf-8")
    (reports / "unrelated").mkdir()
    output = tmp_path / "sentinel-history"
    assert _run_history(monkeypatch, reports, "reference", output) == 0
    assert capsys.readouterr().out.strip() == str(output / "index.html")
    index = (output / "index.html").read_text(encoding="utf-8")
    assert index.index("correction &amp; repeat") < index.index("<h3>regression</h3>")
    assert index.index("<h3>regression</h3>") < index.index("<h3>reference</h3>")
    assert "unrelated" not in index
    assert "<dt>Profiling</dt><dd>Available</dd>" in index
    assert "<dt>Warnings</dt><dd>2</dd>" in index
    assert "<dt>Retained events</dt><dd>3</dd>" in index
    assert {file.name for file in output.iterdir()} == {
        "index.html",
        "run-1.html",
        "run-2.html",
        "run-3.html",
        "compare-1.html",
        "compare-2.html",
    }
    assert "compare-3.html" not in index
    relocated = output.rename(tmp_path / "relocated")
    correction = (relocated / "compare-1.html").read_text(encoding="utf-8")
    regression = (relocated / "compare-2.html").read_text(encoding="utf-8")
    assert 'href="compare-2.html"' in index and 'href="index.html"' in regression
    assert 'href="run-2.html"' in regression
    assert '<h3 id="comparison-evidence">Comparison evidence</h3>' in regression
    assert "DEMO-NEW" in regression and "<td>4.000</td><td>12.000</td><td>+8.000</td>" in regression
    assert "DEMO-NEW" not in correction and "<dt>New</dt><dd>0</dd>" in correction
    assert "DEMO-NEW" in (relocated / "run-2.html").read_text(encoding="utf-8")


def test_history_keeps_linked_runs_and_skips_unresolvable_links(tmp_path, monkeypatch):
    capture = _snapshot(monkeypatch, tmp_path / "capture", [], [])
    reports = tmp_path / "reports"
    reports.mkdir()
    for name in ("linked-bundle", "missing-bundle", "bundle-loop"):
        (reports / name).mkdir()
    try:
        (reports / "linked-directory").symlink_to(capture, target_is_directory=True)
        (reports / "linked-bundle" / "bundle.json").symlink_to(capture / "bundle.json")
        (reports / "missing-bundle" / "bundle.json").symlink_to(tmp_path / "missing")
        (reports / "directory-loop").symlink_to("directory-loop", target_is_directory=True)
        (reports / "bundle-loop" / "bundle.json").symlink_to("bundle.json")
    except OSError:
        pytest.skip("symlinks unavailable")

    output = tmp_path / "html"
    assert _run_history(monkeypatch, reports, "linked-directory", output) == 0
    index = (output / "index.html").read_text(encoding="utf-8")
    assert "<h3>linked-directory</h3>" in index and "<h3>linked-bundle</h3>" in index
    assert {file.name for file in output.iterdir()} == {
        "index.html",
        "run-1.html",
        "run-2.html",
        "compare-2.html",
    }


def test_history_event_file_opt_in_preserves_inline_rows(tmp_path, monkeypatch):
    reports = tmp_path / "reports"
    _snapshot(monkeypatch, reports / "reference", ["DEMO-W001"], [])
    other = reports / "inline"
    other.mkdir()
    _snapshot(monkeypatch, other / "bundle.json", ["DEMO-W002"], [])
    (other / "events.jsonl").write_text("ignored sidecar", encoding="utf-8")
    default = tmp_path / "default"
    explicit = tmp_path / "explicit"
    assert _run_history(monkeypatch, reports, "reference", default) == 0
    details = [path.read_text(encoding="utf-8") for path in default.glob("run-*.html")]
    assert sum("<dt>Exported rows</dt><dd>2</dd>" in page for page in details) == 1
    assert _run_history(monkeypatch, reports, "reference", explicit, "--include-event-files") == 0
    assert all(
        "<dt>Exported rows</dt><dd>2</dd>" in path.read_text(encoding="utf-8")
        for path in explicit.glob("run-*.html")
    )


def test_history_guidance_is_local_to_details_and_uses_optional_event_files(
    tmp_path, monkeypatch, guidance_file
):
    guide, rule = guidance_file
    reports = tmp_path / "reports"
    manager = smonitor.configure(profile="user", handlers=[], event_buffer_size=8)
    write_bundle(reports / "corrected" / "bundle.json")
    manager.emit(
        "WARNING",
        "Invalid cutoff",
        code=rule["code"],
        source=rule["source"],
        extra={"argument": rule["argument"]},
    )
    failed = write_bundle(reports / "failed")
    bundle_path = failed / "bundle.json"
    bundle = json.loads(bundle_path.read_text(encoding="utf-8"))
    bundle["generated_at"] = "2099-01-01T00:00:00Z"
    bundle_path.write_text(json.dumps(bundle), encoding="utf-8")

    plain = tmp_path / "plain"
    summary = tmp_path / "summary"
    guided = tmp_path / "guided"
    assert _run_history(monkeypatch, reports, "corrected", plain, "--include-event-files") == 0
    assert _run_history(monkeypatch, reports, "corrected", summary, "--guidance", str(guide)) == 0
    assert (
        _run_history(
            monkeypatch,
            reports,
            "corrected",
            guided,
            "--guidance",
            str(guide),
            "--include-event-files",
        )
        == 0
    )

    assert (guided / "index.html").read_bytes() == (plain / "index.html").read_bytes()
    action = escape(rule["action"])
    assert action not in (summary / "run-1.html").read_text(encoding="utf-8")
    assert action in (guided / "run-1.html").read_text(encoding="utf-8")
    assert action not in (guided / "run-2.html").read_text(encoding="utf-8")
    comparison = (guided / "compare-1.html").read_text(encoding="utf-8")
    assert 'href="#current-guidance"' in comparison and action in comparison
    assert 'href="#previous-guidance"' not in comparison


@pytest.mark.parametrize("live", [False, True])
def test_history_validates_guidance_before_starting(tmp_path, monkeypatch, capsys, live):
    reports = tmp_path / "reports"
    write_bundle(reports / "reference" / "bundle.json")
    output = tmp_path / "history"
    invalid = tmp_path / "guidance.json"
    invalid.write_text("{", encoding="utf-8")
    mode = ["--serve"] if live else ["--out", str(output)]
    monkeypatch.setattr(
        sys,
        "argv",
        [
            "smonitor",
            "history",
            str(reports),
            "--reference",
            "reference",
            "--guidance",
            str(invalid),
            *mode,
        ],
    )

    assert cli.main() == 2
    result = capsys.readouterr()
    assert "SMONITOR-BUNDLE-GUIDANCE-INVALID" in result.err
    assert result.out == "" and not output.exists()


def test_history_filter_uses_retained_counts_and_distinguishes_missing_counts(
    tmp_path, monkeypatch
):
    reports = tmp_path / "reports"
    code = 'DEMO-"<W001>&'
    _snapshot(monkeypatch, reports / "reference", [code, code], [], include_events=False)
    _snapshot(monkeypatch, reports / "empty", [], [], include_events=False)
    old = _snapshot(monkeypatch, reports / "older", ["DEMO-OLD"], []) / "bundle.json"
    bundle = json.loads(old.read_text(encoding="utf-8"))
    for section in ("report", "triage"):
        del bundle[section]["events_by_code"]
    old.write_text(json.dumps(bundle), encoding="utf-8")

    output = tmp_path / "sentinel-history"
    assert _run_history(monkeypatch, reports, "reference", output) == 0
    index = (output / "index.html").read_text(encoding="utf-8")
    counts = escape(json.dumps({code: 2}), quote=True)
    assert f'data-code-counts="{counts}"' in index
    assert 'data-code-counts="{}"' in index
    assert index.count("data-code-counts=") == 2
    assert "<h3>older</h3>" in index and "DEMO-OLD" not in index
    assert '<input type="search" id="run-code"' in index
    assert "data-version=" not in index and "data-environment=" not in index


def test_history_profiles_saved_runs_with_legacy_timing_counts(tmp_path, monkeypatch):
    reports = tmp_path / "reports"
    name = 'demo."align<#>&'
    _snapshot(monkeypatch, reports / "reference", [], [(name, 4.0), (name, 4.0)])
    _snapshot(monkeypatch, reports / "unprofiled", [], [])
    old = _snapshot(monkeypatch, reports / "older", [], [(name, 8.0)]) / "bundle.json"
    bundle = json.loads(old.read_text(encoding="utf-8"))
    timing = bundle["report"]["timings"][name]
    del timing["sample_count"]
    del timing["p95_ms"]
    old.write_text(json.dumps(bundle), encoding="utf-8")

    output = tmp_path / "sentinel-history"
    assert _run_history(monkeypatch, reports, "reference", output) == 0
    index = (output / "index.html").read_text(encoding="utf-8")
    current = escape(json.dumps({name: [4.0, "2 / 2"]}), quote=True)
    previous = escape(json.dumps({name: [None, "— / 1"]}), quote=True)
    assert f'data-timings="{current}"' in index
    assert f'data-timings="{previous}"' in index
    assert index.count("data-timings=") == 2
    assert name not in index
    assert '<select id="profiling-entry"' in index and 'class="saved-run reference-run"' in index


def test_history_applies_all_redactions_to_details_and_comparisons(tmp_path, monkeypatch):
    reports = tmp_path / "reports"
    _snapshot(monkeypatch, reports / "reference", ["PRIVATE-W001"], [("demo.private", 5.0)])
    _snapshot(
        monkeypatch,
        reports / "protected",
        ["PRIVATE-W001"],
        [("demo.private", 8.0)],
        redact_fields=["code", "fingerprint", "source"],
    )
    output = tmp_path / "sentinel-history"
    assert _run_history(monkeypatch, reports, "reference", output) == 0
    for file in output.glob("*.html"):
        page = file.read_text(encoding="utf-8")
        assert (
            "PRIVATE-W001" not in page
            and "demo.private" not in page
            and "demo.selection" not in page
        )
    index = (output / "index.html").read_text(encoding="utf-8")
    assert "data-code-counts=" not in index and "data-timings=" not in index
    assert "Source redaction hides named profiling entries." in index


def test_history_reports_invalid_run_without_creating_output(tmp_path, monkeypatch, capsys):
    reports = tmp_path / "reports"
    _snapshot(monkeypatch, reports / "reference", ["DEMO-W001"], [])
    invalid = reports / "invalid"
    invalid.mkdir()
    (invalid / "bundle.json").write_text('{"bad": "private payload"}', encoding="utf-8")
    output = tmp_path / "sentinel-history"
    assert _run_history(monkeypatch, reports, "reference", output) == 2
    error = capsys.readouterr().err
    assert "SMONITOR-BUNDLE-HISTORY-RUN-INVALID" in error and "'invalid'" in error
    assert "private payload" not in error
    assert not output.exists()


def test_history_requires_a_reference_and_preserves_existing_output(tmp_path, monkeypatch, capsys):
    reports = tmp_path / "reports"
    _snapshot(monkeypatch, reports / "reference", [], [])
    output = tmp_path / "existing"
    output.mkdir()
    index = output / "index.html"
    index.write_text("Earlier history", encoding="utf-8")
    assert _run_history(monkeypatch, reports, "missing", output) == 2
    assert "SMONITOR-BUNDLE-HISTORY-REFERENCE" in capsys.readouterr().err
    assert _run_history(monkeypatch, reports, "reference", output) == 2
    assert "SMONITOR-BUNDLE-RENDER-EXISTS" in capsys.readouterr().err
    assert index.read_text(encoding="utf-8") == "Earlier history"


def test_history_removes_generated_pages_after_write_failure(tmp_path, monkeypatch, capsys):
    from smonitor import _html_index

    reports = tmp_path / "reports"
    _snapshot(monkeypatch, reports / "reference", ["DEMO-W001"], [])
    write = _html_index._write_document

    def fail_index(path, page):
        if path.name == "index.html":
            raise OSError("simulated write failure")
        return write(path, page)

    monkeypatch.setattr(_html_index, "_write_document", fail_index)
    output = tmp_path / "sentinel-history"
    assert _run_history(monkeypatch, reports, "reference", output) == 2
    assert "SMONITOR-BUNDLE-RENDER-WRITE" in capsys.readouterr().err
    assert not output.exists()
    assert (reports / "reference" / "bundle.json").is_file()


def test_live_history_refreshes_with_stable_private_links(tmp_path, monkeypatch, guidance_file):
    from http.client import HTTPConnection
    from queue import Queue
    from threading import Thread

    from smonitor import _html_index, _html_server

    guide, rule = guidance_file
    reports = tmp_path / "reports"
    reference = "a & å"
    policy = tmp_path / "profile.json"
    policy.write_text(
        json.dumps(
            {
                "schema": "smonitor.profiling-policy@1",
                "workload_id": "live-test",
                "checks": [{"name": "demo.private", "max_p95_increase_ms": 1, "min_samples": 1}],
            }
        ),
        encoding="utf-8",
    )
    capture = _snapshot(monkeypatch, reports / reference, ["PRIVATE-W001"], [("demo.private", 5.0)])
    smonitor.get_manager().configure(profiling_hooks=[lambda: {"workload_id": "live-test"}])
    smonitor.get_manager().record_timing("demo.second", 125.25)
    smonitor.get_manager().emit(
        "ERROR",
        "Invalid cutoff",
        code=rule["code"],
        source=rule["source"],
        extra={"argument": rule["argument"]},
    )
    write_bundle(capture, force=True)
    ready = Queue()
    reads = []
    bundle_reads = []
    after_bundle_read = None
    read_run = _html_server._read_index_run
    read_bundle = _html_index._read_run

    def track_reads(name, path, include_event_files, **options):
        reads.append(name)
        return read_run(name, path, include_event_files, **options)

    def track_bundle_reads(name, path, include_event_files, **options):
        bundle_reads.append(name)
        capture = read_bundle(name, path, include_event_files, **options)
        if after_bundle_read is not None:
            after_bundle_read(name)
        return capture

    class TestServer(_html_server.ThreadingHTTPServer):
        def serve_forever(self):
            ready.put(self)
            super().serve_forever()

    monkeypatch.setattr(_html_server, "ThreadingHTTPServer", TestServer)
    monkeypatch.setattr(_html_server, "token_urlsafe", lambda size: "test-session")
    monkeypatch.setattr(_html_server, "_read_index_run", track_reads)
    monkeypatch.setattr(_html_index, "_read_run", track_bundle_reads)
    monkeypatch.setattr(
        sys,
        "argv",
        [
            "smonitor",
            "history",
            str(reports),
            "--reference",
            reference,
            "--serve",
            "--include-event-files",
            "--guidance",
            str(guide),
            "--profiling-policy",
            str(policy),
        ],
    )
    runner = Thread(target=cli.main, daemon=True)
    runner.start()
    server = ready.get(timeout=5)

    def read(page, headers=None):
        request = HTTPConnection("127.0.0.1", server.server_port, timeout=5)
        try:
            request.request("GET", page, headers=headers or {})
            response = request.getresponse()
            assert response.getheader("Cache-Control") == "no-store"
            return response.status, response.read().decode("utf-8"), response.getheader("ETag")
        finally:
            request.close()

    try:
        assert server.server_address[0] == "127.0.0.1"
        base = "/test-session/"
        ref_page = "run-a%20%26%20%C3%A5.html"
        status, initial, revision = read(base)
        assert status == 200 and ref_page in initial and "refreshRuns" in initial
        assert "data-code-counts=" in initial and "PRIVATE-W001" in initial
        assert "data-timings=" not in initial
        assert (
            'data-profiling-spans="[&quot;demo.private&quot;, &quot;demo.second&quot;]"' in initial
        )
        assert "125.25" not in initial
        assert '<select id="run-policy">' in initial
        assert "Diagnostic guidance" not in initial
        assert revision is not None
        assert reads == [reference]
        profile = base + "profiling?span=demo.private"
        assert read("/profiling?span=demo.private", {"If-Match": revision})[0] == 404
        assert read(profile)[0] == 412
        assert read(profile + "&extra=1", {"If-Match": revision})[0] == 400
        status, data, response_revision = read(profile, {"If-Match": revision})
        assert status == 200 and response_revision == revision
        assert json.loads(data) == {reference: [5.0, "1 / 1"]}
        assert read(base + "profiling?span=unknown", {"If-Match": revision})[0] == 404
        guide.unlink()
        policy.unlink()
        reads_before_poll = len(reads)
        assert read(base + "index.html", {"If-None-Match": revision}) == (304, "", revision)
        assert len(reads) == reads_before_poll

        sidecar = capture / "events.jsonl"
        staged = capture / "events.tmp"
        staged.write_bytes(sidecar.read_bytes())
        staged.replace(sidecar)
        status, _, refreshed = read(base + "index.html", {"If-None-Match": revision})
        assert status == 200 and refreshed != revision and len(reads) == reads_before_poll + 1
        assert read(profile, {"If-Match": revision})[0] == 412

        assert read("/index.html")[0] == 404
        assert read(base, {"Host": "unrelated.example"})[0] == 404
        assert read(base + "bundle.json")[0] == 404
        initial_details = read(base + ref_page)[1]
        assert "PRIVATE-W001" in initial_details
        assert escape(rule["action"]) in initial_details

        valid = (
            _snapshot(
                monkeypatch,
                reports / "new",
                ["PRIVATE-W001"],
                [("demo.private", 9.0)],
                redact_fields=["code", "source", "fingerprint"],
            )
            / "bundle.json"
        )
        payload = valid.read_bytes()
        valid.write_text('{"unpublished": "private payload"}', encoding="utf-8")
        status, error, _ = read(base + "index.html", {"If-None-Match": refreshed})
        assert status == 503 and "SMONITOR-BUNDLE-HISTORY-RUN-INVALID" in error
        assert "private payload" not in error
        status, error, _ = read(base + ref_page)
        assert status == 503 and "SMONITOR-BUNDLE-HISTORY-RUN-INVALID" in error
        assert "private payload" not in error and "PRIVATE-W001" not in error

        valid.write_bytes(payload)
        # Opening a detail directly must pick up the unrelated run's redactions.
        status, masked, _ = read(base + ref_page)
        assert status == 200 and "PRIVATE-W001" not in masked
        status, updated, masked_revision = read(base + "index.html", {"If-None-Match": refreshed})
        assert status == 200 and "compare-new.html" in updated and ref_page in updated
        assert "data-code-counts=" not in updated and "PRIVATE-W001" not in updated
        assert "data-timings=" not in updated and "demo.private" not in updated
        status, hidden, _ = read(profile, {"If-Match": masked_revision})
        assert status == 404 and "demo.private" not in hidden and "5.0" not in hidden
        assert 'data-policy-status="insufficient_evidence"' in updated
        unrelated = _snapshot(monkeypatch, reports / "unrelated", [], []) / "bundle.json"
        assert read(base + "index.html")[0] == 200
        for page, expected_reads in (
            (ref_page, [reference]),
            ("compare-new.html", [reference, "new"]),
        ):
            bundle_reads.clear()
            status, content, _ = read(base + page)
            assert status == 200
            assert bundle_reads == expected_reads
            assert "PRIVATE-W001" not in content and "demo.private" not in content
            assert "Diagnostic guidance" not in content
            if page == "compare-new.html":
                assert content.count("<td>Fingerprint counts redacted</td>") == 2
                assert 'id="profiling-policy-title"' in content
                assert (
                    "Insufficient evidence. Source redaction hides named profiling entries."
                    in content
                )

        assert reads == [reference, reference, "new", "new", "new", "unrelated"]
        valid.unlink()
        status, restored, _ = read(base + "index.html", {"If-None-Match": masked_revision})
        assert status == 200 and "PRIVATE-W001" in restored and "demo.private" in restored
        assert "compare-new.html" not in restored
        assert reads == [reference, reference, "new", "new", "new", "unrelated"]
        assert escape(rule["action"]) in read(base + ref_page)[1]

        def publish_redaction(name):
            nonlocal after_bundle_read
            assert name == reference
            after_bundle_read = None
            staged = unrelated.with_name("staged.json")
            staged.write_bytes(payload)
            staged.replace(unrelated)

        after_bundle_read = publish_redaction
        status, changed_during_read, _ = read(base + ref_page)
        assert status == 200 and "PRIVATE-W001" not in changed_during_read
        assert escape(rule["action"]) not in changed_during_read
    finally:
        server.shutdown()
        runner.join(timeout=5)
    assert not runner.is_alive()
