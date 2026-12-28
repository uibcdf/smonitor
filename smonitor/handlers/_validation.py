"""Validate handler instances without calling them or disclosing their values."""

from .._diagnostics import CODES


def handler_error(handlers: list) -> str | None:
    for index, handler in enumerate(handlers):
        if isinstance(handler, type) or not callable(getattr(handler, "handle", None)):
            return CODES["SMONITOR-CONFIG-HANDLER-INVALID"]["message"].format(index=index)
    return None
