from __future__ import annotations

import logging
import warnings
from typing import Optional

from ..core import runtime
from ..core.capture import get_capture_policy
from ..core.levels import _level_value
from ..core.manager import _is_silenced_source, get_manager

#: `logging.captureWarnings(True)` routes Python warnings through this logger.
_WARNINGS_LOGGER = "py.warnings"


class SmonitorLoggingHandler(logging.Handler):
    def emit(self, record: logging.LogRecord) -> None:
        if getattr(record, "smonitor", False):
            return
        if record.name == _WARNINGS_LOGGER and runtime.replaying_catalog_warning():
            # Already emitted as a structured catalog event; this is the same
            # diagnostic coming back as formatted text with no code or fields.
            return
        manager = get_manager()
        config = manager.config
        if not config.enabled:
            return

        policy = get_capture_policy()
        level = record.levelname
        threshold = config.level
        # Scoped level validation stays in emit() for unusual records.
        if (
            type(level) is str
            and type(threshold) is str
            and (level != threshold or config.silence)
            and (policy.extra or len(level) <= 32)
        ):
            if level != threshold and _level_value(level) < _level_value(threshold):
                return
            if config.silence:
                source = record.name
                if not policy.extra:
                    source = source[:256] if type(source) is str else None
                if _is_silenced_source(source, config.silence):
                    return

        message = ""
        if policy.exception_text:
            try:
                message = record.getMessage()
            except Exception:
                message = str(record.msg)
        manager.emit(
            record.levelname,
            message,
            source=record.name,
            extra={"module": record.module, "funcName": record.funcName},
        )


_installed_handler: Optional[SmonitorLoggingHandler] = None
_owned_warning_hook = None


def _release_warning_hook() -> None:
    global _owned_warning_hook
    if _owned_warning_hook is not None:
        current = warnings.showwarning
        logging.captureWarnings(False)
        if current is not _owned_warning_hook:
            warnings.showwarning = current
        _owned_warning_hook = None


def enable_logging(*, capture_warnings: bool = False) -> None:
    global _installed_handler, _owned_warning_hook
    root_logger = logging.getLogger()
    if _installed_handler is None and not root_logger.handlers:
        _installed_handler = SmonitorLoggingHandler()
        root_logger.addHandler(_installed_handler)
    if not capture_warnings:
        _release_warning_hook()
    elif _owned_warning_hook is None:
        previous = warnings.showwarning
        logging.captureWarnings(True)
        # An application that already enabled capture retains ownership.
        if warnings.showwarning is not previous:
            _owned_warning_hook = warnings.showwarning


def disable_logging() -> None:
    global _installed_handler
    if _installed_handler is not None:
        logging.getLogger().removeHandler(_installed_handler)
        _installed_handler = None
    _release_warning_hook()
