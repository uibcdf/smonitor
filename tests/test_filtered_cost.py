"""Avoid constructing discarded previews without changing admitted diagnostics."""

import json
from hashlib import sha256

import pytest

import smonitor
from smonitor.core import manager as manager_module
from smonitor.core.fingerprint import build_event_fingerprint
from smonitor.handlers.memory import MemoryHandler


@pytest.mark.parametrize("options", [{"level": "WARNING"}, {"enabled": False}])
def test_filtered_opt_out_does_not_construct_an_event(monkeypatch, options):
    manager = smonitor.configure(handlers=[], event_buffer_size=4, **options)
    inspected = []

    class Opaque:
        def __str__(self):
            inspected.append("stringified")
            return "opaque"

    def unexpected(*args, **kwargs):
        pytest.fail("built a discarded preview")

    with monkeypatch.context() as scoped:
        scoped.setattr(manager_module, "get_context", unexpected)
        scoped.setattr(manager_module, "build_event_fingerprint", unexpected)
        scoped.setattr(manager_module, "build_human_summary", unexpected)
        scoped.setattr(manager, "_resolve_message_and_hint", unexpected)
        event = smonitor.emit(
            "debug",
            "{resource}",
            source="app.call",
            extra={"resource": Opaque()},
            bootstrap_policy=False,
            preview_filtered=False,
        )
    assert event == {}
    assert not inspected
    assert manager.recent_events() == []
    preview = manager.emit("DEBUG", "preview", code="EXAMPLE", extra={"resource": "value"})
    assert preview["human_summary"]["message"] == "preview"
    assert len(preview["fingerprint"]) == 16
    manager.enabled = True


def test_filtered_opt_out_validates_scopes_and_keeps_safe_facts():
    manager = smonitor.configure(handlers=[], level="WARNING", event_buffer_size=2)
    with pytest.raises(smonitor.CapturePolicyError):
        manager.emit("DEBUG", "", safe_extra={"secret": object()}, preview_filtered=False)
    with pytest.raises(smonitor.CapturePolicyError):
        manager.emit("x" * 33, "", metadata_only=True, preview_filtered=False)
    assert manager.emit("DEBUG", "", metadata_only=True, preview_filtered=False) == {}
    event = manager.emit(
        "WARNING",
        "private",
        metadata_only=True,
        safe_extra={"operation": "test"},
        preview_filtered=False,
        extra={"secret": "private"},
    )
    assert event["extra"]["operation"] == "test"
    assert "private" not in json.dumps(event)
    assert manager.recent_events() == [event]


@pytest.mark.parametrize("level", ["WARNING", "warning", "CUSTOM", "DEBUG"])
def test_preview_option_is_independent_of_dispatch(level):
    sink = MemoryHandler()
    manager = smonitor.configure(handlers=[sink], level="INFO", event_buffer_size=4)
    first = manager.emit(level, "example", code="EXAMPLE")
    second = manager.emit(level, "example", code="EXAMPLE", preview_filtered=False)
    if level == "DEBUG":
        assert first["message"] == "example" and second == {}
        assert not sink.events and not manager.recent_events()
    else:
        assert first["fingerprint"] == second["fingerprint"]
        assert first["human_summary"] == second["human_summary"]
        assert len(sink.events) == len(manager.recent_events()) == 2


def test_filtered_exception_skips_context_and_fingerprint_but_preserves_outer_error(monkeypatch):
    manager = smonitor.configure(handlers=[], enabled=True, level="WARNING", event_buffer_size=2)
    original = manager_module.build_event_fingerprint
    sources = []

    def record(**kwargs):
        sources.append(kwargs["source"])
        return original(**kwargs)

    monkeypatch.setattr(manager_module, "build_event_fingerprint", record)

    @smonitor.signal(exception_level="DEBUG")
    def probe():
        raise LookupError("controlled")

    @smonitor.signal
    def outer():
        probe()

    with pytest.raises(LookupError):
        outer()
    assert sources == [__name__ + ".outer"]
    assert manager.recent_events()[0]["level"] == "ERROR"


@pytest.mark.parametrize(
    "extra",
    [
        {},
        {"resource": 'x"λ\n'},
        {"retry_attempt": 3, "retry_exhausted": False, "caller": {"z": 2, "a": [1]}},
    ],
)
def test_fingerprint_preserves_canonical_encoding(extra):
    encoded = json.dumps(
        {"code": "DEMO", "source": "app.é", "exception_type": "", "extra": extra},
        ensure_ascii=True,
        separators=(",", ":"),
        sort_keys=True,
        default=str,
    )
    assert (
        build_event_fingerprint(
            code="DEMO",
            source="app.é",
            exception_type=None,
            extra={**extra, "ignored": True},
        )
        == sha256(encoded.encode("utf-8")).hexdigest()[:16]
    )
