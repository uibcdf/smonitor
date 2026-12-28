"""Bounded task-local receipts for selected catalog diagnostics."""

from __future__ import annotations

from contextlib import contextmanager
from contextvars import ContextVar
from threading import Lock
from typing import Iterable, Iterator

from .._diagnostics import ObservationError

_INVALID = "SMONITOR-DIAGNOSTIC-OBSERVATION-INVALID"
_MAX_ITEMS = 1024
_current_observation: ContextVar[_DiagnosticObservation | None] = ContextVar(
    "smonitor_diagnostic_observation", default=None
)


def _label(value) -> bool:
    return type(value) is str and 0 < len(value) <= 256


def _selection(values: Iterable[str]) -> frozenset[str]:
    if isinstance(values, (str, bytes)):
        raise ObservationError(_INVALID)
    labels = set()
    try:
        for index, label in enumerate(values):
            if index >= _MAX_ITEMS or not _label(label):
                raise ObservationError(_INVALID)
            labels.add(label)
    except TypeError:
        raise ObservationError(_INVALID) from None
    return frozenset(labels)


class _DiagnosticObservation:
    def __init__(self, manager, operation_id, providers, sources, codes, limit):
        self._manager = manager
        self._operation_id = operation_id
        self._providers = providers
        self._sources = sources
        self._codes = codes
        self._limit = limit
        self._events = []
        self._overflow = 0
        self._lock = Lock()
        self._generation = manager._disabled_generation
        self._disabled = not manager.enabled

    def _record(self, manager, event) -> None:
        level, code, source = event.get("level"), event.get("code"), event.get("source")
        if (
            type(level) is not str
            or level not in ("WARNING", "ERROR", "CRITICAL")
            or not _label(code)
            or not _label(source)
            or (self._codes is not None and code not in self._codes)
        ):
            return
        provider = source.partition(".")[0]
        if provider not in self._providers or not isinstance(manager._codes.get(code), dict):
            return
        if source not in self._sources and source not in manager._signals:
            source = provider
        with self._lock:
            # An inherited task may outlive its parent's context.
            if self._manager is not manager:
                return
            if len(self._events) < self._limit:
                self._events.append({"source": source, "code": code, "level": level})
            else:
                self._overflow += 1

    def _interrupted(self) -> bool:
        return self._disabled or (
            self._manager is not None and self._generation != self._manager._disabled_generation
        )

    def _close(self) -> None:
        with self._lock:
            self._disabled = self._interrupted()
            self._manager = None

    def snapshot(self) -> dict:
        """Return a detached receipt. A closed scope's receipt is final."""
        with self._lock:
            disabled = self._interrupted()
            coverage = "complete"
            if disabled or self._overflow:
                coverage = "partial" if self._events else "unavailable"
            return {
                "operation_id": self._operation_id,
                "coverage": coverage,
                "monitoring_disabled": disabled,
                "events": [item.copy() for item in self._events],
                "overflow": self._overflow,
            }


@contextmanager
def observe_diagnostics(
    *,
    operation_id: str,
    providers: Iterable[str],
    sources: Iterable[str] = (),
    codes: Iterable[str] | None = None,
    max_events: int = 128,
) -> Iterator[_DiagnosticObservation]:
    """Observe selected routed catalog warnings and errors in the innermost scope.

    Enter before the operation and call the yielded object's ``snapshot()`` on
    exit. Providers approve source roots. Registered signals and explicitly
    approved sources retain their full label. Other labels reduce to the root.
    Coverage refers to admission after aggregation, filters and transforms,
    independent of delivery to any particular handler.
    """
    from .manager import get_manager

    if not _label(operation_id) or type(max_events) is not int or not 1 <= max_events <= _MAX_ITEMS:
        raise ObservationError(_INVALID)
    roots = _selection(providers)
    if any("." in root for root in roots):
        raise ObservationError(_INVALID)
    observation = _DiagnosticObservation(
        get_manager(),
        operation_id,
        roots,
        _selection(sources),
        None if codes is None else _selection(codes),
        max_events,
    )
    token = _current_observation.set(observation)
    try:
        yield observation
    finally:
        _current_observation.reset(token)
        observation._close()
