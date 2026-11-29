"""Serve the saved-run history on the local machine."""

from __future__ import annotations

import json
from hashlib import sha256
from html import escape
from http import HTTPStatus
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from secrets import token_urlsafe
from threading import Lock
from urllib.parse import quote

from ._diagnostics import BundleRenderError
from ._html_index import (
    _compare_page,
    _details_page,
    _history_inputs,
    _index_page,
    _read_history,
    _read_index_run,
    _run_links,
)
from ._html_report import _Redactions

_REFRESH_SCRIPT = """
const refreshStatus = document.getElementById('refresh-status');

async function refreshRuns() {
  try {
    if (document.hidden) return;
    const current = document.querySelector('.saved-runs');
    if (current.contains(document.activeElement) || profileList.contains(document.activeElement)) return;
    const response = await fetch('index.html', {
      cache: 'no-store',
      headers: {'If-None-Match': current.dataset.revision},
    });
    if (response.status === 304) {
      refreshStatus.textContent = '';
      return;
    }
    const body = await response.text();
    if (!response.ok) {
      refreshStatus.textContent = body;
      return;
    }
    const next = new DOMParser().parseFromString(body, 'text/html').querySelector('.saved-runs');
    const focus = document.activeElement;
    if (!current.contains(focus) && !profileList.contains(focus)) {
      current.replaceWith(next);
      updateRunFilters();
      updateProfiling();
    }
    refreshStatus.textContent = '';
  } catch {
    refreshStatus.textContent = refreshStatus.dataset.unavailable;
  } finally {
    window.setTimeout(refreshRuns, 5000);
  }
}

window.setTimeout(refreshRuns, 5000);
"""


def _diagnostic(error):
    return f"[{error.code}] {error}"


def _file_stamp(path):
    metadata = path.stat()
    return (
        metadata.st_dev,
        metadata.st_ino,
        metadata.st_size,
        metadata.st_mtime_ns,
        metadata.st_ctime_ns,
    )


def _history_stamps(inputs, include_event_files):
    stamps = {}
    for name, bundle in sorted(inputs.items()):
        try:
            stamp = _file_stamp(bundle)
            events = None
            if include_event_files:
                try:
                    events = _file_stamp(bundle.with_name("events.jsonl"))
                except FileNotFoundError:
                    pass
        except OSError as error:
            raise BundleRenderError(
                "SMONITOR-BUNDLE-HISTORY-RUN-INVALID", run=repr(name)
            ) from error
        stamps[name] = (stamp, events)
    return stamps


def _index_cache(inputs, stamps, previous, include_event_files):
    """Keep validated summaries for the runs in the current history."""
    cache = {}
    for name, stamp in stamps.items():
        entry = previous.get(name)
        if entry is None or entry[0] != stamp:
            run, redactions = _read_index_run(name, inputs[name], include_event_files)
            entry = (stamp, run, redactions)
        cache[name] = entry
    return cache


def serve_history(directory, reference, port, *, include_event_files=False):
    """Watch saved snapshots from a private URL on IPv4 loopback."""
    inputs = _history_inputs(directory, reference)
    stamps = _history_stamps(inputs, include_event_files)
    cached = _index_cache(inputs, stamps, {}, include_event_files)
    index_lock = Lock()
    prefix = f"/{token_urlsafe(24)}/"
    unavailable = escape(
        _diagnostic(BundleRenderError("SMONITOR-BUNDLE-HISTORY-SERVE")), quote=True
    )
    status = f'<p id="refresh-status" role="status" data-unavailable="{unavailable}"></p>'

    class HistoryHandler(BaseHTTPRequestHandler):
        timeout = 5

        def log_message(self, format, *args):
            # The request path includes the session's access key.
            pass

        def _reply(self, status_code, content="", content_type="text/plain", *, revision=None):
            self.send_response(status_code)
            if revision:
                self.send_header("ETag", revision)
            self.send_header("Cache-Control", "no-store")
            self.send_header("X-Content-Type-Options", "nosniff")
            self.send_header("Referrer-Policy", "no-referrer")
            if status_code == HTTPStatus.NOT_MODIFIED:
                self.end_headers()
                return
            payload = content.encode("utf-8")
            self.send_header("Content-Type", f"{content_type}; charset=utf-8")
            self.send_header("Content-Length", str(len(payload)))
            self.end_headers()
            self.wfile.write(payload)

        def do_GET(self):
            port = self.server.server_port
            host = "127.0.0.1" if port == 80 else f"127.0.0.1:{port}"
            if self.headers.get("Host") != host or not self.path.startswith(prefix):
                self._reply(HTTPStatus.NOT_FOUND, HTTPStatus.NOT_FOUND.phrase)
                return
            try:
                path = self.path.removeprefix(prefix)
                if path in {"", "index.html"}:
                    self._index()
                    return
                view = self._view(path)
            except BundleRenderError as error:
                self._reply(HTTPStatus.SERVICE_UNAVAILABLE, _diagnostic(error))
                return
            if view is None:
                self._reply(HTTPStatus.NOT_FOUND, HTTPStatus.NOT_FOUND.phrase)
            else:
                self._reply(HTTPStatus.OK, view, "text/html")

        def _index_data(self):
            nonlocal cached
            with index_lock:
                inputs = _history_inputs(directory, reference)
                stamps = _history_stamps(inputs, include_event_files)
                revision = f'"{sha256(json.dumps(stamps).encode("ascii")).hexdigest()}"'
                if self.headers.get("If-None-Match") == revision:
                    return revision, None
                cached = _index_cache(inputs, stamps, cached, include_event_files)
                return revision, cached

        def _index(self):
            revision, entries = self._index_data()
            if entries is None:
                self._reply(HTTPStatus.NOT_MODIFIED, revision=revision)
                return
            views = {}
            redactions = _Redactions((), False, False)
            for name, (_, run, policy) in entries.items():
                views[name] = run
                redactions = redactions.combine(policy)
            links = self._links(views)
            page = _index_page(
                views,
                reference,
                links,
                redactions,
                refresh_script=_REFRESH_SCRIPT,
                status=status,
                revision=revision,
            )
            self._reply(HTTPStatus.OK, page, "text/html", revision=revision)

        def _links(self, views):
            return _run_links(((name, quote(name, safe="")) for name in views), reference)

        def _view(self, path):
            inputs = _history_inputs(directory, reference)
            views, redactions = _read_history(inputs, include_event_files)
            for name, (details_file, comparison_file) in self._links(views).items():
                if path == details_file:
                    return _details_page(name, views[name], comparison_file)
                if path == comparison_file:
                    return _compare_page(name, reference, views, redactions, details_file)
            return None

    try:
        with ThreadingHTTPServer(("127.0.0.1", port), HistoryHandler) as server:
            print(f"http://127.0.0.1:{server.server_port}{prefix}", flush=True)
            server.serve_forever()
    except KeyboardInterrupt:
        return
    except OSError as error:
        raise BundleRenderError("SMONITOR-BUNDLE-HISTORY-SERVE") from error
