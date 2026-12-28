from __future__ import annotations

import re
from collections import OrderedDict
from copy import deepcopy
from dataclasses import dataclass, field
from math import inf, isfinite
from random import random
from threading import RLock
from time import monotonic
from typing import Any, Dict, Iterable, List, Tuple

from ..core.capture import DETAILED, get_capture_policy
from ..core.fingerprint import build_event_fingerprint
from ..core.human_summary import build_human_summary

_FINGERPRINT_FIELDS = frozenset({"code", "source", "exception_type", "extra"})
_SUMMARY_FIELDS = frozenset({"code", "source", "level", "message", "extra"})


def _refresh_derived_fields(event: Dict[str, Any], changed: set[str]) -> None:
    """Refresh only dependencies changed by routes, respecting explicit drops."""
    extra = event.get("extra")
    if not isinstance(extra, dict):
        extra = {}
    if "fingerprint" in event and not _FINGERPRINT_FIELDS.isdisjoint(changed):
        event["fingerprint"] = build_event_fingerprint(
            code=event.get("code"),
            source=event.get("source"),
            exception_type=event.get("exception_type"),
            extra=extra,
        )
    if "human_summary" in event and not _SUMMARY_FIELDS.isdisjoint(changed):
        event["human_summary"] = build_human_summary(
            level=event.get("level"),
            message=event.get("message"),
            source=event.get("source"),
            code=event.get("code"),
            hint=extra.get("hint"),
            extra=extra,
        )


def _parse_rate_limit(
    value: Any, *, tolerate_bad_window: bool = False
) -> Tuple[int, int, float | None] | None:
    if not isinstance(value, str):
        return None
    ratio, has_window, window = value.partition("@")
    try:
        keep, total = map(int, ratio.split("/"))
    except ValueError:
        return None
    if total <= 0 or not 0 <= keep <= total:
        return None

    window_s = None
    if has_window:
        try:
            window_s = float(window)
        except ValueError:
            pass
        if window_s is None or not isfinite(window_s) or window_s < 0:
            if not tolerate_bad_window:
                return None
            window_s = None
    return keep, total, window_s


@dataclass(slots=True)
class _RateLimit:
    keep: int
    total: int
    window_s: float | None
    counters: Dict[str, int] = field(default_factory=dict)
    deadlines: OrderedDict[str, float] = field(default_factory=OrderedDict)
    _peak_groups: int = 0

    def next_expiry(self) -> float:
        return next(iter(self.deadlines.values()), inf)

    def expire(self, now: float) -> float:
        deadlines = self.deadlines
        if not deadlines:
            return inf
        oldest, expiry = next(iter(deadlines.items()))
        if now <= expiry:
            return expiry
        if now > next(reversed(deadlines.values())):
            deadlines.clear()
            self.counters.clear()
            self._peak_groups = 0
            return inf
        while now > expiry:
            del deadlines[oldest]
            del self.counters[oldest]
            oldest, expiry = next(iter(deadlines.items()))
        if 2 * len(deadlines) < self._peak_groups:
            # Deleting entries alone can leave both tables at burst capacity.
            self.deadlines = deadlines.copy()
            self.counters = self.counters.copy()
            self._peak_groups = len(deadlines)
        return expiry

    def allows(self, event: Dict[str, Any]) -> bool:
        if self.keep == 0 or self.keep == self.total:
            return bool(self.keep)
        if code := event.get("code"):
            key = f"{code}|{event.get('source')}"
        else:
            key = event.get("message") or "__default__"
        count = self.counters.get(key, 0)
        if (window_s := self.window_s) is not None:
            now = monotonic()
            expiry = self.deadlines.get(key)
            if expiry is None:
                self._peak_groups = max(self._peak_groups, len(self.deadlines) + 1)
            elif now > expiry:
                count = 0
            self.deadlines[key] = now + window_s
            self.deadlines.move_to_end(key)
        self.counters[key] = (count + 1) % self.total
        return count < self.keep


class PolicyEngine:
    """Policy engine for routing/filtering/transforms."""

    def __init__(self) -> None:
        self._routes: List[Dict[str, Any]] = []
        self._filters: Tuple[Tuple[Dict[str, Any], _RateLimit | None], ...] = ()
        self._timed_limits: Tuple[_RateLimit, ...] = ()
        self._next_rate_expiry = inf
        self._filter_lock = RLock()

    def set_routes(self, routes: List[Dict[str, Any]]) -> None:
        self._routes = routes or []

    def set_filters(self, filters: List[Dict[str, Any]]) -> None:
        rules = deepcopy(filters or [])
        with self._filter_lock:
            compiled = []
            for index, rule in enumerate(rules):
                if index < len(self._filters) and rule == self._filters[index][0]:
                    compiled.append(self._filters[index])
                    continue
                spec = _parse_rate_limit(rule.get("rate_limit"), tolerate_bad_window=True)
                limiter = None
                if spec is not None:
                    keep, total, window_s = spec
                    limiter = _RateLimit(keep, total, window_s if 0 < keep < total else None)
                compiled.append((rule, limiter))
            self._filters = tuple(compiled)
            self._timed_limits = tuple(
                limiter
                for _, limiter in compiled
                if limiter is not None and limiter.window_s is not None
            )
            self._next_rate_expiry = min(
                (limiter.next_expiry() for limiter in self._timed_limits), default=inf
            )

    def get_routes(self) -> List[Dict[str, Any]]:
        return list(self._routes)

    def get_filters(self) -> List[Dict[str, Any]]:
        return deepcopy([rule for rule, _ in self._filters])

    def apply(
        self,
        event: Dict[str, Any],
        handlers: Iterable[Any],
    ) -> Tuple[Dict[str, Any], List[Any]]:
        return event, self.route(event, handlers) or []

    def route(self, event: Dict[str, Any], handlers: Iterable[Any]) -> List[Any] | None:
        """Transform in place. Only filtered events return None."""
        if self._filters and not self._passes_filters(event):
            return None

        target_handlers = list(handlers)
        if not self._routes:
            return target_handlers
        allow_transforms = get_capture_policy() == DETAILED
        changed = set()
        for rule in self._routes:
            when = rule.get("when", {})
            if not self._match(event, when):
                continue
            transform = rule.get("transform")
            if allow_transforms and isinstance(transform, dict):
                event.update(transform)
                changed.update(transform)
            set_fields = rule.get("set")
            if allow_transforms and isinstance(set_fields, dict):
                event.update(set_fields)
                changed.update(set_fields)
            set_extra = rule.get("set_extra")
            if allow_transforms and isinstance(set_extra, dict):
                extra = event.get("extra")
                if not isinstance(extra, dict):
                    extra = {}
                extra.update(set_extra)
                event["extra"] = extra
                changed.add("extra")
            rename = rule.get("rename")
            if allow_transforms and isinstance(rename, dict):
                for old, new in rename.items():
                    if old in event:
                        event[new] = event.pop(old)
                        changed.update((old, new))
            drop_fields = rule.get("drop_fields")
            if allow_transforms and isinstance(drop_fields, list):
                for key in drop_fields:
                    event.pop(key, None)
                    changed.add(key)
            add_tags = rule.get("add_tags")
            if allow_transforms and isinstance(add_tags, list):
                current = event.get("tags") or []
                if isinstance(current, list):
                    event["tags"] = list(dict.fromkeys(current + add_tags))
            names = rule.get("send_to") or []
            if names:
                target_handlers = [
                    h
                    for h in target_handlers
                    if (getattr(h, "name", None) in names or h.__class__.__name__ in names)
                ]
        if changed:
            _refresh_derived_fields(event, changed)
        return target_handlers

    def _passes_filters(self, event: Dict[str, Any]) -> bool:
        with self._filter_lock:
            if self._next_rate_expiry != inf and (now := monotonic()) > self._next_rate_expiry:
                self._next_rate_expiry = min(
                    (limiter.expire(now) for limiter in self._timed_limits), default=inf
                )
            for rule, limiter in self._filters:
                if not self._match(event, rule.get("when", {})):
                    continue
                sample = rule.get("sample")
                if isinstance(sample, (int, float)):
                    if sample <= 0:
                        return False
                    if sample < 1.0 and random() > sample:
                        return False
                if rule.get("drop") is True:
                    return False
                if limiter is not None:
                    starts_window = limiter.window_s is not None and not limiter.deadlines
                    admitted = limiter.allows(event)
                    if starts_window:
                        # Refreshes only move existing deadlines later.
                        self._next_rate_expiry = min(self._next_rate_expiry, limiter.next_expiry())
                    if not admitted:
                        return False
        return True

    def _match(self, event: Dict[str, Any], when: Dict[str, Any]) -> bool:
        for key, value in when.items():
            if key.endswith("_prefix"):
                field = key[:-7]
                if not self._op_prefix(event.get(field), value):
                    return False
                continue
            if isinstance(value, dict):
                if not self._match_ops(event.get(key), value):
                    return False
            else:
                field_value = event.get(key)
                if isinstance(field_value, list):
                    if value not in field_value:
                        return False
                else:
                    if field_value != value:
                        return False
        return True

    def _match_ops(self, field_value: Any, ops: Dict[str, Any]) -> bool:
        for op, val in ops.items():
            if op == "eq" and field_value != val:
                return False
            if op == "in" and field_value not in val:
                return False
            if op == "prefix" and not self._op_prefix(field_value, val):
                return False
            if op == "contains" and (field_value is None or val not in field_value):
                return False
            if op == "regex" and (field_value is None or re.search(val, str(field_value)) is None):
                return False
        return True

    def _op_prefix(self, field_value: Any, prefix: Any) -> bool:
        if field_value is None:
            return False
        return str(field_value).startswith(str(prefix))
