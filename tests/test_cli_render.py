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
            "assert not {'smonitor._html_report', 'smonitor._html_history', "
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
    assert "Source redaction hides named profiling entries" in page
    assert "***" in page
    for sensitive in ("PRIVATE-W001", "demo.selection", "demo.private", fingerprint):
        assert sensitive not in page


def test_render_comparison_needs_counts_to_report_absence(tmp_path, monkeypatch):
    previous = tmp_path / "previous.json"
    previous.write_text('{"report": {}}', encoding="utf-8")
    current = _snapshot(monkeypatch, tmp_path / "current.json", ["DEMO-NEW"], [])
    output = tmp_path / "sentinel.html"
    assert _run_render(monkeypatch, current, output, "--previous", str(previous)) == 0
    page = output.read_text(encoding="utf-8")
    assert "needs retained fingerprint counts from both bundles" in page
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
    assert "DEMO-NEW" in regression and "<td>4.000</td><td>12.000</td><td>+8.000</td>" in regression
    assert "DEMO-NEW" not in correction and "<dt>New</dt><dd>0</dd>" in correction
    assert "DEMO-NEW" in (relocated / "run-2.html").read_text(encoding="utf-8")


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


def test_live_history_refreshes_with_stable_private_links(tmp_path, monkeypatch):
    from http.client import HTTPConnection
    from queue import Queue
    from threading import Thread

    from smonitor import _html_server

    reports = tmp_path / "reports"
    reference = "a & å"
    capture = _snapshot(monkeypatch, reports / reference, ["PRIVATE-W001"], [("demo.private", 5.0)])
    ready = Queue()
    reads = []
    read_run = _html_server._read_index_run

    def track_reads(name, path, include_event_files, **options):
        reads.append(name)
        return read_run(name, path, include_event_files, **options)

    class TestServer(_html_server.ThreadingHTTPServer):
        def serve_forever(self):
            ready.put(self)
            super().serve_forever()

    monkeypatch.setattr(_html_server, "ThreadingHTTPServer", TestServer)
    monkeypatch.setattr(_html_server, "token_urlsafe", lambda size: "test-session")
    monkeypatch.setattr(_html_server, "_read_index_run", track_reads)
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
        assert "data-timings=" in initial and "demo.private" in initial
        assert revision is not None
        assert reads == [reference]
        reads_before_poll = len(reads)
        assert read(base + "index.html", {"If-None-Match": revision}) == (304, "", revision)
        assert len(reads) == reads_before_poll

        sidecar = capture / "events.jsonl"
        staged = capture / "events.tmp"
        staged.write_bytes(sidecar.read_bytes())
        staged.replace(sidecar)
        status, _, refreshed = read(base + "index.html", {"If-None-Match": revision})
        assert status == 200 and refreshed != revision and len(reads) == reads_before_poll + 1

        assert read("/index.html")[0] == 404
        assert read(base, {"Host": "unrelated.example"})[0] == 404
        assert read(base + "bundle.json")[0] == 404
        assert "PRIVATE-W001" in read(base + ref_page)[1]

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

        valid.write_bytes(payload)
        status, updated, masked_revision = read(base + "index.html", {"If-None-Match": refreshed})
        assert status == 200 and "compare-new.html" in updated and ref_page in updated
        assert "data-code-counts=" not in updated and "PRIVATE-W001" not in updated
        assert "data-timings=" not in updated and "demo.private" not in updated
        assert reads == [reference, reference, "new", "new"]
        for page in (ref_page, "compare-new.html"):
            status, content, _ = read(base + page)
            assert status == 200
            assert "PRIVATE-W001" not in content and "demo.private" not in content

        valid.unlink()
        status, restored, _ = read(base + "index.html", {"If-None-Match": masked_revision})
        assert status == 200 and "PRIVATE-W001" in restored and "demo.private" in restored
        assert "compare-new.html" not in restored
        assert reads == [reference, reference, "new", "new"]
    finally:
        server.shutdown()
        runner.join(timeout=5)
    assert not runner.is_alive()
