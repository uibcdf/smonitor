import logging
from contextlib import nullcontext

import pytest

import smonitor
from smonitor.core.manager import get_manager
from smonitor.emitters import exceptions as ex_emit
from smonitor.emitters import logging as log_emit
from smonitor.handlers.memory import MemoryHandler


def test_logging_from_a_handler_does_not_feed_back_into_that_handler():
    logger = logging.Logger("client.logging", level=logging.WARNING)
    destination_calls = []
    native_messages = []

    class NativeHandler(logging.Handler):
        def emit(self, record):
            native_messages.append(record.getMessage())

    class LoggingDestination:
        def handle(self, event, *, profile):
            destination_calls.append(event["message"])
            if event["message"] == "outer":
                logger.warning("nested")

    logger.addHandler(log_emit.SmonitorLoggingHandler())
    logger.addHandler(NativeHandler())
    sink = MemoryHandler()
    smonitor.configure(
        level="WARNING",
        handlers=[LoggingDestination(), sink],
        capture_logging=False,
    )

    logger.warning("outer")

    assert destination_calls == ["outer"]
    assert native_messages == ["nested", "outer"]
    assert [event["message"] for event in sink.events] == ["nested", "outer"]


@pytest.mark.parametrize(
    ("options", "source", "level", "scope"),
    [
        ({"enabled": False}, "client.work", "WARNING", None),
        ({"level": "WARNING"}, "client.work", "INFO", None),
        ({"level": "WARNING"}, "client.work", "CUSTOM", None),
        ({"silence": ["client"]}, "client.work", "WARNING", None),
        (
            {"silence": ["a" * 256]},
            "a" * 257,
            "WARNING",
            smonitor.CapturePolicy(extra=False),
        ),
    ],
)
def test_logging_handler_skips_formatting_for_suppressed_records(options, source, level, scope):
    class Payload:
        calls = 0

        def __str__(self):
            self.calls += 1
            return "payload"

    payload = Payload()
    settings = {"enabled": True, "level": "WARNING", **options}
    manager = smonitor.configure(handlers=[], event_buffer_size=10, **settings)
    handler = log_emit.SmonitorLoggingHandler()
    record = logging.LogRecord(source, logging.WARNING, __file__, 1, "%s", (payload,), None)
    record.levelname = level

    with nullcontext() if scope is None else smonitor.diagnostic_scope(scope):
        handler.emit(record)
    rejected = manager.recent_events()
    formatting_calls = payload.calls

    manager.configure(enabled=True, level="DEBUG", silence=[], handlers=[])
    handler.emit(record)

    assert formatting_calls == 0
    assert rejected == []
    assert payload.calls == 1
    assert manager.recent_events()[-1]["message"] == "payload"


def test_logging_handler_ignores_smonitor_tagged_records():
    manager = smonitor.configure(profile="user", handlers=[], event_buffer_size=10)
    start = manager.report()["warnings_total"]

    record = logging.LogRecord(
        name="x",
        level=logging.WARNING,
        pathname=__file__,
        lineno=1,
        msg="hello",
        args=(),
        exc_info=None,
    )
    setattr(record, "smonitor", True)
    log_emit.SmonitorLoggingHandler().emit(record)
    assert manager.report()["warnings_total"] == start


def test_logging_handler_preserves_scoped_level_validation():
    smonitor.configure(enabled=True, level="WARNING", handlers=[])
    record = logging.LogRecord("client.work", logging.INFO, __file__, 1, "payload", (), None)
    record.levelname = "x" * 33

    with smonitor.diagnostic_scope(), pytest.raises(smonitor.CapturePolicyError):
        log_emit.SmonitorLoggingHandler().emit(record)


def test_logging_handler_fallback_when_getmessage_breaks():
    class BadMsg:
        def __str__(self):
            return "fallback-msg"

    class BadRecord(logging.LogRecord):
        def getMessage(self):
            raise RuntimeError("broken")

    manager = smonitor.configure(profile="user", handlers=[], event_buffer_size=10)
    record = BadRecord(
        name="x",
        level=logging.WARNING,
        pathname=__file__,
        lineno=1,
        msg=BadMsg(),
        args=(),
        exc_info=None,
    )
    log_emit.SmonitorLoggingHandler().emit(record)
    events = manager.recent_events()
    assert events[-1]["message"] == "fallback-msg"


def test_enable_logging_does_not_install_if_root_has_handlers():
    root = logging.getLogger()
    old_handlers = list(root.handlers)
    temp_handler = logging.StreamHandler()
    root.handlers = [temp_handler]

    log_emit._installed_handler = None
    log_emit.enable_logging(capture_warnings=False)
    assert log_emit._installed_handler is None

    root.handlers = old_handlers


def test_exception_emitter_calls_original_excepthook(monkeypatch):
    called = {}

    def fake_original(exc_type, exc, tb):
        called["type"] = exc_type.__name__

    manager = get_manager()
    smonitor.configure(profile="user", handlers=[], event_buffer_size=10)
    monkeypatch.setattr(ex_emit, "_original_excepthook", fake_original)

    ex_emit._smonitor_excepthook(RuntimeError, RuntimeError("boom"), None)
    events = manager.recent_events()
    assert events[-1]["exception_type"] == "RuntimeError"
    assert called["type"] == "RuntimeError"
