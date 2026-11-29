"""Submit a prepared snapshot to an explicitly selected loopback receiver."""

from http import HTTPStatus
from http.client import HTTPConnection, HTTPException

from ._diagnostics import BundleRenderError
from ._sentinel_receive import _parse_snapshot, _read_writer_token, _snapshot_bytes, _valid_key

_FAILURES = {
    HTTPStatus.UNAUTHORIZED: "SMONITOR-BUNDLE-SEND-AUTH",
    HTTPStatus.CONFLICT: "SMONITOR-BUNDLE-SEND-CONFLICT",
}


def send_snapshot(source, port, token_file, *, run, revision):
    """Validate and send one snapshot without reporting its contents or credential."""
    if not _valid_key(run, revision):
        raise BundleRenderError("SMONITOR-BUNDLE-RECEIVE-KEY")
    if type(port) is not int or not 1 <= port <= 65535:
        raise BundleRenderError("SMONITOR-BUNDLE-SEND-CONNECTION")
    raw = _snapshot_bytes(source)
    _parse_snapshot(raw)
    token = _read_writer_token(token_file)
    connection = HTTPConnection("127.0.0.1", port, timeout=5)
    try:
        connection.request(
            "PUT",
            f"/receive/{run}/{revision}",
            body=raw,
            headers={"Content-Type": "application/json", "Authorization": b"Bearer " + token},
        )
        status = connection.getresponse().status
    except (OSError, HTTPException) as error:
        raise BundleRenderError("SMONITOR-BUNDLE-SEND-CONNECTION") from error
    finally:
        connection.close()
    if status != HTTPStatus.NO_CONTENT:
        raise BundleRenderError(_FAILURES.get(status, "SMONITOR-BUNDLE-SEND-REFUSED"))
