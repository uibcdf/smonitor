"""Serve the saved-run history on the local machine."""

from __future__ import annotations

import json
import re
from hashlib import sha256
from hmac import compare_digest
from html import escape
from http import HTTPStatus
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from secrets import token_urlsafe
from threading import Lock
from time import time_ns
from typing import NamedTuple
from urllib.parse import parse_qs, quote

from ._bundle_input import _Redactions
from ._diagnostics import BundleRenderError
from ._html_index import (
    _compare_page,
    _details_page,
    _history_bundles,
    _index_page,
    _index_update,
    _read_history,
    _read_index_run,
    _run_links,
)
from ._profiling_comparison import _hide_profiling_names
from ._profiling_policy import _load_policy
from ._sentinel_receive import (
    _DAY_NS,
    _MAX_SNAPSHOT_BYTES,
    _TOKEN_PATTERN,
    _decode_json,
    _read_bytes,
    _read_writer_token,
    _receive_bytes,
    _valid_key,
)
from .guidance import _load_guidance

_WRITER_NAME = re.compile(r"[a-z0-9][a-z0-9_]{0,31}\Z")
_RECEIVE_STATUS = {
    "SMONITOR-BUNDLE-RECEIVE-BUSY": HTTPStatus.CONFLICT,
    "SMONITOR-BUNDLE-RECEIVE-REVISION": HTTPStatus.CONFLICT,
    "SMONITOR-BUNDLE-RECEIVE-STORAGE": HTTPStatus.SERVICE_UNAVAILABLE,
}

_REFRESH_SCRIPT = """
const refreshStatus = document.getElementById('refresh-status');

function applyRunUpdate(current, update) {
  const old = Array.from(current.children).find(card =>
    card.querySelector('.run-actions a').getAttribute('href') === update.run);
  if (!old || !Number.isInteger(update.position) ||
      update.position < 0 || update.position >= current.children.length) return false;
  const template = document.createElement('template');
  template.innerHTML = update.card;
  const replacement = template.content.firstElementChild;
  if (template.content.childElementCount !== 1 || !replacement.matches('li.saved-run')) return false;
  old.remove();
  current.insertBefore(replacement, current.children[update.position] ?? null);
  current.dataset.revision = update.revision;
  current.dataset.profilingSpans = JSON.stringify(update.spans);
  return true;
}

async function refreshRuns() {
  try {
    if (document.hidden) return;
    const current = document.querySelector('.saved-runs');
    if (current.contains(document.activeElement) || profileList.contains(document.activeElement)) return;
    const response = await fetch('index-update', {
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
    const focus = document.activeElement;
    if (!current.contains(focus) && !profileList.contains(focus)) {
      if (response.headers.get('Content-Type')?.startsWith('application/json')) {
        if (!applyRunUpdate(current, JSON.parse(body))) {
          current.dataset.revision = '';
          return;
        }
      } else {
        const documentUpdate = new DOMParser().parseFromString(body, 'text/html');
        current.replaceWith(documentUpdate.querySelector('.saved-runs'));
        document.querySelector('main > header p').textContent = documentUpdate.querySelector('main > header p').textContent;
      }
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


class _FileStamp(NamedTuple):
    device: int
    inode: int
    size: int
    mtime_ns: int
    ctime_ns: int


def _file_stamp(metadata):
    return _FileStamp(
        metadata.st_dev,
        metadata.st_ino,
        metadata.st_size,
        metadata.st_mtime_ns,
        metadata.st_ctime_ns,
    )


def _history_inventory(directory, reference, include_event_files, *, allow_incomplete=False):
    bundles = _history_bundles(directory, reference, allow_incomplete=allow_incomplete)
    inputs = {}
    stamps = {}
    for name, (bundle, metadata) in sorted(bundles.items()):
        events = None
        if include_event_files:
            try:
                events = _file_stamp(bundle.with_name("events.jsonl").stat())
            except FileNotFoundError:
                pass
            except OSError as error:
                raise BundleRenderError(
                    "SMONITOR-BUNDLE-HISTORY-RUN-INVALID", run=repr(name)
                ) from error
        inputs[name] = bundle
        stamps[name] = (_file_stamp(metadata), events)
    return inputs, stamps


def _index_cache(
    inputs, stamps, previous, include_event_files, *, require_receipt=False, profiling_policy=None
):
    """Keep validated summaries for the runs in the current history."""
    cache = {}
    for name, stamp in stamps.items():
        entry = previous.get(name)
        if entry is None or entry[0] != stamp:
            run, redactions = _read_index_run(
                name,
                inputs[name],
                include_event_files,
                require_receipt=require_receipt,
                profiling_policy=profiling_policy,
            )
            entry = (stamp, run, redactions)
        cache[name] = entry
    return cache


def _history_redactions(entries):
    redactions = _Redactions((), False, False)
    for _, _, policy in entries.values():
        redactions = redactions.combine(policy)
    return redactions


def _history_revision(stamps):
    return f'"{sha256(json.dumps(stamps).encode("ascii")).hexdigest()}"'


def _changed_index_run(stamps, previous, reference, redactions):
    if previous is None:
        return None
    old_stamps, old_redactions = previous
    if stamps.keys() != old_stamps.keys() or redactions != old_redactions:
        return None
    changed = [name for name, stamp in stamps.items() if stamp != old_stamps[name]]
    if len(changed) == 1 and changed[0] != reference:
        return changed[0]
    return None


def _writer_credentials(path):
    try:
        entries = _decode_json(_read_bytes(Path(path), 16 * 1024))
        if not isinstance(entries, dict) or len(entries) > 64:
            raise ValueError
        keys = {}
        for producer, value in entries.items():
            if not _WRITER_NAME.fullmatch(producer) or not isinstance(value, str):
                raise ValueError
            token = value.encode("ascii")
            if not _TOKEN_PATTERN.fullmatch(token) or token in keys.values():
                raise ValueError
            keys[producer] = token
    except (OSError, ValueError, RecursionError) as error:
        raise BundleRenderError("SMONITOR-BUNDLE-RECEIVE-WRITERS") from error
    return keys


def serve_history(
    directory,
    reference,
    port,
    *,
    include_event_files=False,
    guidance_path=None,
    writer_token_file=None,
    writers_file=None,
    visible_days=None,
    profiling_policy_path=None,
):
    """Watch saved snapshots from a private URL on IPv4 loopback."""
    guidance = _load_guidance(guidance_path)
    profiling_policy = _load_policy(profiling_policy_path)
    authorization = (
        b"Bearer " + _read_writer_token(writer_token_file)
        if writer_token_file is not None
        else None
    )
    if writers_file is not None:
        _writer_credentials(writers_file)
    receiving = writers_file is not None or authorization is not None
    if receiving:
        try:
            Path(directory).mkdir(parents=True, exist_ok=True)
        except OSError as error:
            raise BundleRenderError("SMONITOR-BUNDLE-HISTORY-SERVE") from error

    def inventory():
        inputs, stamps = _history_inventory(
            directory,
            reference,
            include_event_files,
            allow_incomplete=receiving or visible_days is not None,
        )
        if visible_days is not None:
            cutoff = time_ns() - visible_days * _DAY_NS
            stamps = {name: stamp for name, stamp in stamps.items() if stamp[0].mtime_ns >= cutoff}
            inputs = {name: inputs[name] for name in stamps}
        return inputs, stamps

    inputs, stamps = inventory()
    cached = _index_cache(
        inputs,
        stamps,
        {},
        include_event_files,
        require_receipt=receiving,
        profiling_policy=profiling_policy,
    )
    index_lock = Lock()
    revisions = {}
    prefix = f"/{token_urlsafe(24)}/"
    unavailable = escape(
        _diagnostic(BundleRenderError("SMONITOR-BUNDLE-HISTORY-SERVE")), quote=True
    )
    status = f'<p id="refresh-status" role="status" data-unavailable="{unavailable}"></p>'

    def refresh_cache(inputs, stamps):
        nonlocal cached
        cached = _index_cache(
            inputs,
            stamps,
            cached,
            include_event_files,
            require_receipt=receiving,
            profiling_policy=profiling_policy,
        )
        return cached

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
            if status_code == HTTPStatus.UNAUTHORIZED:
                self.send_header("WWW-Authenticate", "Bearer")
            if status_code in {HTTPStatus.NOT_MODIFIED, HTTPStatus.NO_CONTENT}:
                self.end_headers()
                return
            payload = content.encode("utf-8")
            self.send_header("Content-Type", f"{content_type}; charset=utf-8")
            self.send_header("Content-Length", str(len(payload)))
            self.end_headers()
            self.wfile.write(payload)

        def _on_loopback(self):
            port = self.server.server_port
            host = "127.0.0.1" if port == 80 else f"127.0.0.1:{port}"
            return self.headers.get_all("Host") == [host]

        def do_GET(self):
            if not self._on_loopback() or not self.path.startswith(prefix):
                self._reply(HTTPStatus.NOT_FOUND, HTTPStatus.NOT_FOUND.phrase)
                return
            try:
                path = self.path.removeprefix(prefix)
                if path in {"", "index.html", "index-update"}:
                    self._index(incremental=path == "index-update")
                    return
                if path == "profiling" or path.startswith("profiling?"):
                    self._profile(path.partition("?")[2])
                    return
                view = self._view(path)
            except BundleRenderError as error:
                self._reply(HTTPStatus.SERVICE_UNAVAILABLE, _diagnostic(error))
                return
            if view is None:
                self._reply(HTTPStatus.NOT_FOUND, HTTPStatus.NOT_FOUND.phrase)
            else:
                self._reply(HTTPStatus.OK, view, "text/html")

        def do_PUT(self):
            parts = self.path.split("/")
            if (
                not receiving
                or not self._on_loopback()
                or len(parts) != 4
                or parts[:2] != ["", "receive"]
            ):
                self._reply(HTTPStatus.NOT_FOUND, HTTPStatus.NOT_FOUND.phrase)
                return
            run, revision_text = parts[2:]
            try:
                expected = authorization
                if writers_file is not None:
                    producer, separator, name = run.partition("--")
                    token = _writer_credentials(writers_file).get(producer)
                    expected = b"Bearer " + token if separator and name and token else None
            except BundleRenderError as error:
                self._reply(HTTPStatus.SERVICE_UNAVAILABLE, _diagnostic(error))
                return
            headers = self.headers.get_all("Authorization", [])
            if (
                expected is None
                or len(headers) != 1
                or not compare_digest(headers[0].encode("latin-1"), expected)
            ):
                self._reply(HTTPStatus.UNAUTHORIZED, HTTPStatus.UNAUTHORIZED.phrase)
                return
            revision = int(revision_text) if _decimal(revision_text, 16) else 0
            if not _valid_key(run, revision):
                self._reply(
                    HTTPStatus.BAD_REQUEST,
                    _diagnostic(BundleRenderError("SMONITOR-BUNDLE-RECEIVE-KEY")),
                )
                return
            self._put_snapshot(run, revision)

        def _put_snapshot(self, run, revision):
            lengths = self.headers.get_all("Content-Length", [])
            input_error = _diagnostic(BundleRenderError("SMONITOR-BUNDLE-RECEIVE-INPUT"))
            if (
                len(lengths) != 1
                or self.headers.get("Transfer-Encoding") is not None
                or self.headers.get_content_type() != "application/json"
                or not _decimal(lengths[0], 16)
            ):
                self._reply(HTTPStatus.BAD_REQUEST, input_error)
                return
            size = int(lengths[0])
            if size > _MAX_SNAPSHOT_BYTES:
                self._reply(HTTPStatus.REQUEST_ENTITY_TOO_LARGE, input_error)
                return
            try:
                raw = self.rfile.read(size)
                if len(raw) != size:
                    raise BundleRenderError("SMONITOR-BUNDLE-RECEIVE-INPUT")
                _receive_bytes(raw, directory, run=run, revision=revision)
            except TimeoutError:
                self._reply(HTTPStatus.BAD_REQUEST, input_error)
            except BundleRenderError as error:
                self._reply(
                    _RECEIVE_STATUS.get(error.code, HTTPStatus.BAD_REQUEST), _diagnostic(error)
                )
            else:
                self._reply(HTTPStatus.NO_CONTENT)

        def _index_data(self):
            with index_lock:
                inputs, stamps = inventory()
                revision = _history_revision(stamps)
                base = self.headers.get("If-None-Match")
                if base == revision:
                    return revision, stamps, None, None
                return revision, stamps, refresh_cache(inputs, stamps), revisions.get(base)

        def _index(self, *, incremental):
            for _ in range(2):
                revision, stamps, entries, previous = self._index_data()
                if entries is None:
                    self._reply(HTTPStatus.NOT_MODIFIED, revision=revision)
                    return
                redactions = _history_redactions(entries)
                changed = (
                    _changed_index_run(stamps, previous, reference, redactions)
                    if incremental
                    else None
                )
                content_type, body = self._index_body(entries, redactions, revision, changed)
                with index_lock:
                    if inventory()[1] != stamps:
                        continue
                    # Keep the current and previous served revisions for concurrent readers.
                    revisions.pop(revision, None)
                    revisions[revision] = (stamps, redactions)
                    if len(revisions) > 2:
                        del revisions[next(iter(revisions))]
                self._reply(HTTPStatus.OK, body, content_type, revision=revision)
                return
            raise BundleRenderError("SMONITOR-BUNDLE-HISTORY-SERVE")

        def _index_body(self, entries, redactions, revision, changed):
            views = {name: run for name, (_, run, _) in entries.items()}
            current_reference = reference if reference in views else None
            if changed is not None:
                link = self._links((changed,), current_reference)[changed]
                update = _index_update(
                    views,
                    changed,
                    current_reference,
                    link,
                    redactions,
                    revision,
                    profiling_policy=profiling_policy,
                )
                return "application/json", json.dumps(update, ensure_ascii=False)
            links = self._links(views, current_reference)
            page = _index_page(
                views,
                current_reference,
                links,
                redactions,
                refresh_script=_REFRESH_SCRIPT,
                status=status,
                revision=revision,
                profiling_policy=profiling_policy,
            )
            return "text/html", page

        def _profile(self, query):
            try:
                options = parse_qs(query, strict_parsing=True, max_num_fields=1, errors="strict")
                (span,) = options["span"]
            except (KeyError, ValueError):
                self._reply(HTTPStatus.BAD_REQUEST, HTTPStatus.BAD_REQUEST.phrase)
                return

            with index_lock:
                inputs, stamps = inventory()
                revision = _history_revision(stamps)
                entries = (
                    refresh_cache(inputs, stamps)
                    if self.headers.get("If-Match") == revision
                    else None
                )
            if entries is None:
                self._reply(HTTPStatus.PRECONDITION_FAILED, revision=revision)
                return
            if _hide_profiling_names(_history_redactions(entries)):
                self._reply(HTTPStatus.NOT_FOUND, HTTPStatus.NOT_FOUND.phrase)
                return
            values = {
                name: run.timings[span]
                for name, (_, run, _) in entries.items()
                if span in run.timings
            }
            if not any(p95 is not None for p95, _ in values.values()):
                self._reply(HTTPStatus.NOT_FOUND, HTTPStatus.NOT_FOUND.phrase)
                return
            payload = json.dumps(values, ensure_ascii=False)
            if inventory()[1] != stamps:
                self._reply(HTTPStatus.PRECONDITION_FAILED)
                return
            self._reply(HTTPStatus.OK, payload, "application/json", revision=revision)

        def _links(self, views, current_reference):
            return _run_links(((name, quote(name, safe="")) for name in views), current_reference)

        def _view(self, path):
            for _ in range(2):
                result = self._read_view(path)
                if result is None:
                    return None
                stamps, page = result
                # A writer can publish stricter redactions while this page is rendered.
                if inventory()[1] == stamps:
                    return page
            raise BundleRenderError("SMONITOR-BUNDLE-HISTORY-SERVE")

        def _read_view(self, path):
            with index_lock:
                inputs, stamps = inventory()
                current_reference = reference if reference in inputs else None
                for name, (details_file, comparison_file) in self._links(
                    inputs, current_reference
                ).items():
                    if path in {details_file, comparison_file}:
                        entries = refresh_cache(inputs, stamps)
                        break
                else:
                    return None

            selected = {name: inputs[name]}
            details = path == details_file
            if not details:
                selected[current_reference] = inputs[current_reference]
            views, redactions = _read_history(
                selected,
                include_event_files,
                require_receipt=receiving,
                guidance=guidance,
                redactions=_history_redactions(entries),
            )
            if details:
                return stamps, _details_page(name, views[name], comparison_file)
            return stamps, _compare_page(
                name,
                current_reference,
                views,
                redactions,
                details_file,
                profiling_policy=profiling_policy,
            )

    try:
        with ThreadingHTTPServer(("127.0.0.1", port), HistoryHandler) as server:
            print(f"http://127.0.0.1:{server.server_port}{prefix}", flush=True)
            server.serve_forever()
    except KeyboardInterrupt:
        return
    except OSError as error:
        raise BundleRenderError("SMONITOR-BUNDLE-HISTORY-SERVE") from error


def _decimal(value, max_digits):
    return 0 < len(value) <= max_digits and value.isascii() and value.isdecimal()
