import logging
import sys
import warnings

import smonitor
from smonitor.emitters import exceptions as ex_emit
from smonitor.emitters import logging as log_emit
from smonitor.emitters import warnings as warn_emit
from smonitor.handlers.memory import MemoryHandler


def test_disabled_monitor_preserves_native_warnings_and_logging(monkeypatch, capsys):
    root = logging.getLogger()
    monkeypatch.setattr(root, "handlers", [])
    # Keep native output observable under pytest's warning recorder.
    monkeypatch.setattr(
        warnings, "showwarning", lambda message, *a, **k: print(message, file=sys.stderr)
    )
    original = warnings.showwarning
    sink = MemoryHandler()
    manager = smonitor.configure(handlers=[sink], enabled=False)
    for via_property in (False, True):
        if via_property:
            manager.enabled = True
            logging.getLogger("consumer").warning("captured")
            manager.enabled = False
        assert warnings.showwarning is original
        assert root.handlers == []
        warnings.simplefilter("always")
        warnings.warn("native warning", stacklevel=1)
        logging.getLogger("consumer").warning("native log")
        output = capsys.readouterr().err
        assert "native warning" in output and "native log" in output
    assert [event["message"] for event in sink.events] == ["captured"]


def test_warning_opt_out_and_bridge_transitions(monkeypatch):
    monkeypatch.setattr(logging.getLogger(), "handlers", [])
    original = warnings.showwarning
    sink = MemoryHandler()
    manager = smonitor.configure(handlers=[sink], capture_logging=True, capture_warnings=False)
    assert warnings.showwarning is original
    for via_logging in (False, True, False, True):
        manager.configure(capture_logging=via_logging, capture_warnings=True)
        warnings.showwarning("once", UserWarning, "test.py", 1)
    manager.configure(capture_warnings=False)
    assert warnings.showwarning is original
    assert [event["source"] for event in sink.events] == ["test.py", "py.warnings"] * 2


def test_disable_preserves_application_owned_hooks(monkeypatch):
    handler = logging.NullHandler()
    monkeypatch.setattr(logging.getLogger(), "handlers", [handler])
    logging.captureWarnings(True)
    try:
        application_hook = warnings.showwarning
        monkeypatch.setattr(sys, "excepthook", sys.excepthook)
        manager = smonitor.configure(capture_exceptions=True)

        def replacement(*args):
            pass

        sys.excepthook = replacement
        manager.configure(enabled=False)
        assert warnings.showwarning is application_hook
        assert sys.excepthook is replacement
        assert logging.getLogger().handlers == [handler]
    finally:
        logging.captureWarnings(False)


def test_releasing_logging_bridge_keeps_replacement_warning_hook(monkeypatch):
    monkeypatch.setattr(warnings, "showwarning", warnings.showwarning)
    manager = smonitor.configure()

    def replacement(*args):
        pass

    warnings.showwarning = replacement
    manager.enabled = False
    assert warnings.showwarning is replacement


def test_warnings_enable_and_disable_roundtrip():
    original = warnings.showwarning
    warn_emit.disable_warnings()
    warn_emit.enable_warnings()
    assert warnings.showwarning == warn_emit._smonitor_showwarning
    warn_emit.disable_warnings()
    assert warnings.showwarning == original


def test_warnings_disable_does_not_clobber_foreign_hook():
    original = warnings.showwarning

    def foreign_showwarning(*_args, **_kwargs):
        return None

    warn_emit.disable_warnings()
    warn_emit.enable_warnings()
    warnings.showwarning = foreign_showwarning
    warn_emit.disable_warnings()
    try:
        assert warnings.showwarning is foreign_showwarning
    finally:
        warnings.showwarning = original


def test_logging_disable_when_enabled():
    log_emit.disable_logging()
    log_emit.enable_logging(capture_warnings=True)
    # coverage target: disable paths for installed handler and capture_warnings flag
    log_emit.disable_logging()
    assert log_emit._installed_handler is None


def test_exceptions_enable_and_disable_roundtrip():
    original = sys.excepthook
    ex_emit.disable_exceptions()
    ex_emit.enable_exceptions()
    assert sys.excepthook == ex_emit._smonitor_excepthook
    ex_emit.disable_exceptions()
    assert sys.excepthook == original
