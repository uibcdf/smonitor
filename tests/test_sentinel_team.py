import json
import os
import sys
from contextlib import contextmanager
from http.client import HTTPConnection
from queue import Queue
from threading import Thread
from time import time_ns

import pytest

from smonitor import _html_server, cli

_READER = "/test-reader/"
_WRITER = "Bearer fixture-writer-token-not-a-real-credential"
_SNAPSHOT = json.dumps(
    {
        "schema": "smonitor.sentinel-snapshot@1",
        "report": {"errors_total": 1, "events_by_code": {"DEMO-E001": 1}},
        "redactions": {"drop_extra": True, "drop_context": True, "redact_fields": []},
    }
).encode()


@pytest.fixture
def team_history(tmp_path, monkeypatch):
    inbox = tmp_path / "team"
    key_file = tmp_path / "writer.key"
    key_file.write_text(_WRITER.removeprefix("Bearer ") + "\n", encoding="ascii")
    ready = Queue()

    class TestServer(_html_server.ThreadingHTTPServer):
        def serve_forever(self):
            ready.put(self)
            super().serve_forever()

    monkeypatch.setattr(_html_server, "ThreadingHTTPServer", TestServer)
    monkeypatch.setattr(_html_server, "token_urlsafe", lambda size: _READER.strip("/"))

    @contextmanager
    def serve(**options):
        runner = Thread(
            target=_html_server.serve_history,
            args=(inbox, "run-reference", 0),
            kwargs={"writer_token_file": key_file, **options},
            daemon=True,
        )
        runner.start()
        server = ready.get(timeout=5)

        def request(method, path, *, body=None, headers=None):
            connection = HTTPConnection("127.0.0.1", server.server_port, timeout=5)
            try:
                connection.request(method, path, body=body, headers=headers or {})
                response = connection.getresponse()
                assert response.getheader("Cache-Control") == "no-store"
                return response.status, response.read().decode(), dict(response.getheaders())
            finally:
                connection.close()

        try:
            yield request, server.server_port
        finally:
            server.shutdown()
            runner.join(timeout=5)
        assert not runner.is_alive()

    return inbox, serve


def _upload(request, run, revision=1, *, body=_SNAPSHOT, token=_WRITER, **headers):
    return request(
        "PUT",
        f"/receive/{run}/{revision}",
        body=body,
        headers={"Content-Type": "application/json", "Authorization": token, **headers},
    )


def test_team_history_separates_reading_and_writing_and_checks_payloads(team_history):
    inbox, serve = team_history
    with serve() as (request, _):
        result, empty, _ = request("GET", _READER)
        assert result == 200 and "No saved runs are visible." in empty
        assert request("GET", "/index.html", headers={"Authorization": _WRITER})[0] == 404
        assert _upload(request, "reference", token="Bearer test-reader")[0] == 401
        assert _upload(request, "reference", Host="unrelated.example")[0] == 404
        assert request("PUT", _READER, body=_SNAPSHOT, headers={"Authorization": _WRITER})[0] == 404
        assert _upload(request, "reference", body=b"", **{"Content-Length": "100000"})[0] == 413
        status, body, _ = _upload(request, "reference", body=b'{"argv":["private-marker"]}')
        assert status == 400 and "SMONITOR-BUNDLE-RECEIVE-INPUT" in body
        assert "private-marker" not in body and not list(inbox.iterdir())

        assert _upload(request, "reference")[0] == 204
        receipt = inbox / "run-reference" / "bundle.json"
        stamp = receipt.stat().st_mtime_ns
        assert _upload(request, "reference")[0] == 204 and receipt.stat().st_mtime_ns == stamp
        updated = _SNAPSHOT.replace(b'"errors_total": 1', b'"errors_total": 2')
        assert _upload(request, "reference", body=updated)[0] == 409
        assert _upload(request, "reference", 2, body=updated)[0] == 204
        assert _upload(request, "reference")[0] == 409
        assert len(list(inbox.glob("*/bundle.json"))) == 1

        status, report, _ = request("GET", _READER + "run-run-reference.html")
        assert status == 200 and "<dt>Errors</dt><dd>2</dd>" in report
        assert "DEMO-E001" in report and _WRITER not in report
        raw = inbox / "run-local"
        raw.mkdir()
        (raw / "bundle.json").write_text('{"report":{},"events":[{"message":"private-marker"}]}')
        status, body, _ = request("GET", _READER + "run-run-local.html")
        assert (
            status == 503
            and "SMONITOR-BUNDLE-TEAM-RECEIPT" in body
            and "private-marker" not in body
        )


def test_visibility_window_expires_reference_links_without_rewriting_receipts(
    team_history, monkeypatch
):
    inbox, serve = team_history
    now = [time_ns()]
    monkeypatch.setattr(_html_server, "time_ns", lambda: now[0])
    with serve(visible_days=1) as (request, _):
        assert _upload(request, "reference")[0] == 204
        assert _upload(request, "current")[0] == 204
        reference = inbox / "run-reference" / "bundle.json"
        near_cutoff = now[0] - _html_server._DAY_NS + 1_000_000_000
        os.utime(reference, ns=(near_cutoff, near_cutoff))
        near_cutoff = reference.stat().st_mtime_ns
        status, page, headers = request("GET", _READER)
        assert status == 200 and "Reference run run-reference" in page
        assert "compare-run-current.html" in page
        etag = headers["ETag"]
        assert request("GET", _READER, headers={"If-None-Match": etag})[0] == 304

        now[0] += 2_000_000_000
        status, page, headers = request(
            "GET", _READER + "index-update", headers={"If-None-Match": etag}
        )
        assert status == 200 and headers["ETag"] != etag
        assert headers["Content-Type"].startswith("text/html")
        assert "Reference run unavailable" in page and "run-run-current.html" in page
        assert "run-run-reference.html" not in page and "compare-run-current.html" not in page
        assert request("GET", _READER + "run-run-reference.html")[0] == 404
        assert request("GET", _READER + "compare-run-current.html")[0] == 404
        assert (
            _upload(request, "reference")[0] == 204 and reference.stat().st_mtime_ns == near_cutoff
        )
        assert request("GET", _READER + "run-run-reference.html")[0] == 404
        assert _upload(request, "reference", 2)[0] == 204
        assert request("GET", _READER + "run-run-reference.html")[0] == 200
        assert request("GET", _READER + "compare-run-current.html")[0] == 200


def test_index_update_returns_one_card_and_falls_back_for_global_changes(team_history, monkeypatch):
    inbox, serve = team_history
    with serve() as (request, _):
        for name in ("reference", "current", "other"):
            assert _upload(request, name)[0] == 204
        status, _, headers = request("GET", _READER)
        assert status == 200
        first = headers["ETag"]
        path = _READER + "index-update"

        def refresh(revision):
            return request("GET", path, headers={"If-None-Match": revision})

        assert refresh(first)[:2] == (304, "")
        assert request("GET", "/index-update")[0] == 404

        updated = json.loads(_SNAPSHOT)
        updated["generated_at"] = "2026-01-01T00:00:00+00:00"
        updated["report"]["errors_total"] = 2
        updated["report"]["timings"] = {
            "demo.span": {"p95_ms": 12.5, "sample_count": 24, "count": 25}
        }
        assert _upload(request, "current", 2, body=json.dumps(updated).encode())[0] == 204
        status, body, headers = refresh(first)
        assert status == 200 and headers["Content-Type"].startswith("application/json")
        after = headers["ETag"]
        update = json.loads(body)
        assert update["revision"] == after and after != first
        assert update["run"] == "run-run-current.html" and update["position"] == 0
        assert "<dt>Errors</dt><dd>2</dd>" in update["card"] and "data-timings=" not in body
        assert update["spans"] == ["demo.span"]
        status, timing, _ = request(
            "GET", _READER + "profiling?span=demo.span", headers={"If-Match": after}
        )
        assert status == 200 and json.loads(timing) == {"run-current": [12.5, "24 / 25"]}
        assert "run-run-other.html" not in body and "run-run-reference.html" not in body
        status, full, headers = request("GET", _READER)
        assert status == 200 and headers["ETag"] == after and update["card"] in full
        assert refresh(after)[:2] == (304, "")

        # A changed reference can affect profiling policy results on every card.
        assert _upload(request, "reference", 2, body=json.dumps(updated).encode())[0] == 204
        status, body, headers = refresh(after)
        assert status == 200 and headers["Content-Type"].startswith("text/html")
        assert "run-run-other.html" in body
        reference_changed = headers["ETag"]
        assert refresh(first)[2]["Content-Type"].startswith("text/html")

        redacted = json.loads(_SNAPSHOT)
        redacted["redactions"]["redact_fields"] = ["code"]
        redacted["report"].pop("events_by_code")
        assert _upload(request, "current", 3)[0] == 204
        render_update = _html_server._index_update

        def publish_redaction(*args, **kwargs):
            result = render_update(*args, **kwargs)
            assert _upload(request, "other", 2, body=json.dumps(redacted).encode())[0] == 204
            return result

        monkeypatch.setattr(_html_server, "_index_update", publish_redaction)
        status, body, headers = refresh(reference_changed)
        assert status == 200 and headers["Content-Type"].startswith("text/html")
        assert "DEMO-E001" not in body and "data-code-counts=" not in body

        # An unvalidated replacement must not produce a usable update.
        receipt = inbox / "run-other" / "bundle.json"
        receipt.write_text('{"unpublished": "private-marker"}', encoding="utf-8")
        status, body, _ = refresh(headers["ETag"])
        assert status == 503 and "SMONITOR-BUNDLE-TEAM-RECEIPT" in body
        assert "private-marker" not in body


def test_team_writer_namespaces_and_revocation(team_history, tmp_path):
    inbox, serve = team_history
    registry = tmp_path / "writers.json"
    key_a, key_b = "a" * 43, "b" * 43
    registry.write_text(json.dumps({"alpha": key_a, "beta": key_b}))
    with serve(writer_token_file=None, writers_file=registry) as (request, _):
        assert _upload(request, "alpha--analysis", token=f"Bearer {key_a}")[0] == 204
        assert _upload(request, "beta--analysis", token=f"Bearer {key_b}")[0] == 204
        assert _upload(request, "beta--analysis", 2, token=f"Bearer {key_a}")[0] == 401
        assert _upload(request, "unscoped", token=f"Bearer {key_a}")[0] == 401
        partial = registry.with_suffix(".tmp")
        partial.write_text(json.dumps({"beta": key_b}))
        partial.replace(registry)
        assert _upload(request, "alpha--analysis", 2, token=f"Bearer {key_a}")[0] == 401
        assert _upload(request, "beta--analysis", 2, token=f"Bearer {key_b}")[0] == 204
        assert request("GET", _READER)[0] == 200
        registry.write_text('{"alpha":"invalid"}')
        assert _upload(request, "beta--analysis", 3, token=f"Bearer {key_b}")[0] == 503
        assert request("GET", _READER)[0] == 200
    assert json.loads((inbox / "run-alpha--analysis" / "bundle.json").read_text())["revision"] == 1
    assert json.loads((inbox / "run-beta--analysis" / "bundle.json").read_text())["revision"] == 2


def test_send_cli_submits_and_retries_one_scoped_snapshot(
    team_history, tmp_path, monkeypatch, capsys
):
    inbox, serve = team_history
    registry = tmp_path / "writers.json"
    key_file = tmp_path / "analysis.key"
    key = "k" * 43
    key_file.write_text(key, encoding="ascii")
    registry.write_text(json.dumps({"analysis": key}), encoding="ascii")
    input_path = tmp_path / "snapshot.json"
    input_path.write_bytes(_SNAPSHOT)
    with serve(writer_token_file=None, writers_file=registry) as (_, port):
        argv = [
            "smonitor",
            "send",
            str(input_path),
            "--port",
            str(port),
            "--token-file",
            str(key_file),
            "--run",
            "analysis--pilot",
            "--revision",
            "1",
        ]
        monkeypatch.setattr(sys, "argv", argv)
        capsys.readouterr()
        assert cli.main() == 0
        assert json.loads(capsys.readouterr().out) == {"run": "analysis--pilot", "revision": 1}
        receipt = inbox / "run-analysis--pilot" / "bundle.json"
        original = receipt.stat().st_mtime_ns
        assert cli.main() == 0 and receipt.stat().st_mtime_ns == original
        capsys.readouterr()
        argv[-3] = "other--pilot"
        assert cli.main() == 2
        assert "SMONITOR-BUNDLE-SEND-AUTH" in capsys.readouterr().err
        assert not (inbox / "run-other--pilot").exists()


def test_send_rejects_rich_input_before_connecting(tmp_path, monkeypatch):
    from smonitor import _sentinel_send

    source = tmp_path / "raw.json"
    source.write_text('{"report":{},"argv":["private"]}', encoding="utf-8")

    def unexpected_connection(*args, **kwargs):
        pytest.fail("Malformed source reached the transport")

    monkeypatch.setattr(_sentinel_send, "HTTPConnection", unexpected_connection)
    with pytest.raises(ValueError, match="not a valid Sentinel exchange snapshot"):
        _sentinel_send.send_snapshot(source, 8765, tmp_path / "unused.key", run="pilot", revision=1)
