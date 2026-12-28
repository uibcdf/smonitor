"""Shared severity ordering for admission and incident reports."""

_LEVEL_ORDER = {
    "DEBUG": 10,
    "INFO": 20,
    "WARNING": 30,
    "ERROR": 40,
    "CRITICAL": 50,
}


def _level_value(level: str) -> int:
    return _LEVEL_ORDER.get(str(level).upper(), _LEVEL_ORDER["INFO"])
