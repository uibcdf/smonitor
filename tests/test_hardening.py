import threading
import warnings

import pytest

import smonitor
from smonitor.handlers.memory import MemoryHandler


def test_event_retention_failure_preserves_delivery_and_history():
    delivered = []

    class Sink:
        def handle(self, event, *, profile):
            delivered.append(event["code"])

    manager = smonitor.configure(handlers=[Sink()], event_buffer_size=1)
    manager.emit("WARNING", "first", code="FIRST")
    opaque = threading.Lock()
    event = manager.emit("ERROR", "synthetic", code="BAD", extra={"value": opaque})
    assert event["extra"]["value"] is opaque
    assert delivered == ["FIRST", "BAD"]
    assert [row["code"] for row in manager.recent_events()] == ["FIRST"]
    report = smonitor.collect_bundle()["report"]
    assert report["event_retention_failures"] == 1
    assert report["handler_errors_total"] == 0
    assert report["errors_total"] == 1
    assert report["events_buffered"] == 1
    manager.emit("WARNING", "after", code="AFTER")
    assert manager.report()["events_by_code"] == {"AFTER": 1}


def test_failed_copy_never_replaces_an_application_exception_or_exposes_its_payload():
    class Opaque:
        def __deepcopy__(self, memo):
            raise RuntimeError("private-copy-error")

        def __str__(self):
            raise AssertionError("no string fallback")

    manager = smonitor.configure(handlers=[], event_buffer_size=2)
    failure = ValueError("original")
    with pytest.raises(ValueError) as caught:
        try:
            raise failure
        finally:
            manager.emit("ERROR", "demo", extra={"opaque": Opaque()})
    assert caught.value is failure
    assert "private-copy-error" not in str(manager.report())
    assert manager.report()["event_retention_failures"] == 1


def test_retention_skips_disabled_buffer_and_propagates_interrupts():
    class Interrupt:
        def __deepcopy__(self, memo):
            raise KeyboardInterrupt

    manager = smonitor.configure(handlers=[], event_buffer_size=0)
    manager.emit("WARNING", "demo", extra={"opaque": Interrupt()})
    manager.configure(event_buffer_size=1)
    with pytest.raises(KeyboardInterrupt):
        manager.emit("WARNING", "demo", extra={"opaque": Interrupt()})
    assert "event_retention_failures" not in manager.report()


def test_cleared_buffer_ignores_a_stale_failed_copy():
    manager = smonitor.configure(handlers=[], event_buffer_size=2)

    class ClearDuringCopy:
        def __deepcopy__(self, memo):
            manager.configure(event_buffer_size=0)
            manager.configure(event_buffer_size=1)
            manager.emit("WARNING", "new", code="FRESH")
            raise TypeError

    manager.emit("WARNING", "old", extra={"value": ClearDuringCopy()})
    report = manager.report()
    assert report["events_by_code"] == {"FRESH": 1}
    assert "event_retention_failures" not in report


@pytest.mark.parametrize("fail", [False, True])
def test_nested_emission_skips_only_the_active_handler(fail):
    calls = []

    class EmittingHandler:
        name = "memory"
        __hash__ = None

        def handle(self, event, *, profile):
            calls.append(event["message"])
            if event["message"] == "outer":
                smonitor.emit("WARNING", "nested")
                if fail:
                    raise RuntimeError("handler failed")

    sink = MemoryHandler()
    manager = smonitor.configure(
        profile="user",
        handlers=[EmittingHandler(), sink],
        event_buffer_size=10,
        capture_logging=False,
        capture_warnings=False,
        handler_error_threshold=0,
    )

    smonitor.emit("WARNING", "outer")
    smonitor.emit("WARNING", "later")

    assert calls == ["outer", "later"]
    assert [event["message"] for event in sink.events] == ["nested", "outer", "later"]
    assert [event["message"] for event in manager.recent_events()] == ["nested", "outer", "later"]
    assert manager.report()["handler_errors_total"] == int(fail)


def test_handler_errors_counted():
    class BadHandler:
        name = "bad"

        def handle(self, event, profile="user"):
            raise RuntimeError("boom")

    manager = smonitor.configure(profile="user", handlers=[BadHandler()])
    smonitor.emit("WARNING", "x")
    report = manager.report()
    assert report["handler_errors"]["bad"] == 1
    assert report["handler_errors_total"] == 1
    assert "bad" in report["degraded_handlers"]


def test_handler_degradation_threshold_flagged():
    class BadHandler:
        name = "flaky"

        def handle(self, event, profile="user"):
            raise RuntimeError("boom")

    manager = smonitor.configure(profile="user", handlers=[BadHandler()], handler_error_threshold=2)
    smonitor.emit("WARNING", "x")
    smonitor.emit("WARNING", "y")
    report = manager.report()
    assert report["handler_errors"]["flaky"] == 2
    assert any("flaky" in msg for msg in report["runtime_warnings"])


def test_handler_degradation_warning_announced_once():
    class BadHandler:
        name = "once"

        def handle(self, event, profile="user"):
            raise RuntimeError("boom")

    manager = smonitor.configure(
        profile="user",
        handlers=[BadHandler()],
        handler_error_threshold=1,
    )
    with pytest.warns(RuntimeWarning, match="reached error threshold") as caught:
        smonitor.emit("WARNING", "x")
    assert caught[0].filename == smonitor.__file__
    smonitor.emit("WARNING", "y")
    report = manager.report()
    msgs = [m for m in report["runtime_warnings"] if "once" in m]
    assert len(msgs) == 1


def test_handler_warning_as_error_does_not_escape_direct_emit():
    class BadHandler:
        name = "bad"

        def handle(self, event, *, profile):
            raise OSError("sink failed")

    good = MemoryHandler()
    manager = smonitor.configure(
        profile="user",
        handlers=[BadHandler(), good],
        handler_error_threshold=1,
        event_buffer_size=2,
        capture_logging=False,
        capture_warnings=False,
        capture_exceptions=False,
    )
    with warnings.catch_warnings():
        warnings.simplefilter("error", RuntimeWarning)
        event = smonitor.emit("WARNING", "direct emission")
        smonitor.emit("WARNING", "second emission")

    assert event["message"] == "direct emission"
    assert [item["message"] for item in good.events] == ["direct emission", "second emission"]
    assert manager.report()["handler_errors"]["bad"] == 2
    assert len(manager.report()["runtime_warnings"]) == 1
    assert len(manager.recent_events()) == 2


def test_disabled_noop():
    smonitor.configure(enabled=False)

    @smonitor.signal
    def foo():
        return 1

    assert foo() == 1
    smonitor.configure(enabled=True)


def test_emit_does_not_mutate_the_caller_extra():
    """The caller's `extra` dict is an input, not scratch space.

    `emit()` enriches the event's extra with `smonitor`, `title` and the
    resolved `hint`. Writing those into the caller's dict made a reused dict
    accumulate them, so a later event carried a stale hint from an earlier,
    unrelated one.
    """
    smonitor.configure(
        profile="user",
        handlers=[],
        codes={"X-1": {"title": "Titled", "user_message": "msg", "user_hint": "do this"}},
    )

    shared = {"resource": "file.h5"}
    event = smonitor.emit("WARNING", "", code="X-1", source="mylib.f", extra=shared)

    assert shared == {"resource": "file.h5"}
    assert event["extra"] is not shared
    assert event["extra"]["hint"] == "do this"

    # The same dict reused for an unrelated, uncoded event stays clean.
    second = smonitor.emit("WARNING", "other", source="mylib.g", extra=shared)
    assert "hint" not in second["extra"]
    assert "title" not in second["extra"]
