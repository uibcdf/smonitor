"""Opt-in discovery of synchronous Python calls in approved namespaces."""

from __future__ import annotations

import inspect
import re
import sys
import threading
import time
from copy import deepcopy
from dataclasses import dataclass

from ._bottlenecks import _CLOCKS, _rank
from ._call_observation import _CallMonitor, _invalid
from ._diagnostics import ObservationError
from .core.capture import get_capture_policy

_MODULE = re.compile(r"[A-Za-z_]\w*(?:\.[A-Za-z_]\w*)*", re.ASCII)
_UNSUPPORTED = inspect.CO_COROUTINE | inspect.CO_ASYNC_GENERATOR | inspect.CO_GENERATOR


@dataclass(slots=True)
class _Candidate:
    module: str
    label: str
    calls: int = 0
    unwinds: int = 0
    inclusive: int = 0
    exclusive: int = 0

    def totals(self, metric):
        row = {"calls": self.calls, "unwinds": self.unwinds}
        if metric != "calls":
            row["inclusive_" + _CLOCKS[metric]] = self.inclusive
            row["selected_exclusive_" + _CLOCKS[metric]] = self.exclusive
        return row


class _CallDiscovery(_CallMonitor):
    _global_starts = True

    def __init__(self, packages, *, metric, limit, max_candidates, **options):
        if (
            not isinstance(packages, (tuple, list, set, frozenset))
            or not 1 <= len(packages) <= 32
            or not all(type(p) is str and len(p) <= 128 and _MODULE.fullmatch(p) for p in packages)
            or type(metric) is not str
            or metric not in ("wall", "cpu", "calls")
            or type(limit) is not int
            or not 1 <= limit <= 64
            or type(max_candidates) is not int
            or not 1 <= max_candidates <= 4096
        ):
            raise ObservationError("SMONITOR-DISCOVERY-INVALID")
        self._packages = frozenset(packages)
        self._prefixes = tuple(p + "." for p in self._packages)
        self._metric, self._limit = metric, limit
        self._clock = None
        if metric == "wall":
            self._clock = time.perf_counter_ns
        elif metric == "cpu":
            self._clock = time.thread_time_ns
        self._max_candidates = max_candidates
        self._candidates = {}
        self._label_counts = {}
        self._selection = {}
        self._skipped = 0
        self._reason = self._result = None
        super().__init__(
            {}, mode="counts" if metric == "calls" else "timings", max_threads=1, **options
        )

    @staticmethod
    def _initial_targets(targets, identity):
        # A discovery scope starts empty. Only executed code can become a candidate.
        return []

    def _interrupt(self, reason):
        self._reason = reason
        self._dropped += 1
        self._running = False

    def _python_callbacks(self, events):
        return {
            events.PY_START: self._start_callback(),
            events.PY_RETURN: self._finish_python,
            events.PY_UNWIND: self._unwind_event,
        }

    def _start_callback(self):
        # Cache package membership only for this registration. A code object
        # can run with different globals, so check its actual module every time.
        modules = dict.fromkeys(self._packages, True)
        modules[__name__] = modules[_CallMonitor.__module__] = False
        prefixes = self._prefixes
        candidates = self._candidates
        owner, get_ident = self._owner, threading.get_ident
        get_frame = sys._getframe
        lock = self._lock

        def start(code, offset):
            if not self._running or get_ident() != owner:
                return
            try:
                # functools.wraps may have copied __module__ from elsewhere.
                module = dict.get(get_frame(1).f_globals, "__name__")
                selected = modules.get(module) if type(module) is str else False
                if selected is None:
                    selected = module.startswith(prefixes)
                    if len(modules) < 256 and len(module) <= 128:
                        modules[module] = selected
                if not selected:
                    if id(code) in candidates:
                        with lock:
                            if self._running:
                                self._interrupt("ambiguous_code")
                    return
                with lock:
                    if not self._running:
                        return
                    policy = get_capture_policy()
                    if not policy.inherited_context or not policy.extra:
                        self._interrupt("capture_restricted")
                        return
                    key = id(code)
                    candidate = candidates.get(key)
                    if candidate is None:
                        candidate = self._register_candidate(code, key, module)
                        if candidate is None:
                            return
                    elif candidate.module != module:
                        self._interrupt("ambiguous_code")
                        return
                    # Keep the stack in the common monitor for interrupted-scope cleanup.
                    state = self._states[0] if self._states else self._state()
                    stack = state.stack
                    if self._events >= self._max_events:
                        self._interrupt("event_limit")
                        return
                    if len(stack) >= self._max_depth:
                        self._interrupt("depth_limit")
                        return
                    clock = self._clock
                    self._events += 1
                    candidate.calls += 1
                    stack.append((candidate, clock() if clock is not None else 0))
            except Exception:
                self._callback_failed()

        return start

    def _label(self, module, name):
        base = f"{module}.{name}"
        if len(base) > 64:
            base = f"{module[:20]}.{name.rsplit('.', 1)[-1][:43]}"
        suffix = self._label_counts.get(base, 0)
        label = base
        while label in self._selection:
            suffix += 1
            tail = f":{suffix}"
            label = base[: 64 - len(tail)] + tail
        self._label_counts[base] = max(suffix, 1)
        return label

    def _register_candidate(self, code, key, module):
        name = code.co_qualname.replace(".<locals>.", ".")
        if (
            not code.co_flags & inspect.CO_OPTIMIZED
            or code.co_flags & _UNSUPPORTED
            or not _MODULE.fullmatch(module)
            or not _MODULE.fullmatch(name)
        ):
            self._skipped += 1
            return None
        if len(self._candidates) >= self._max_candidates:
            self._interrupt("candidate_limit")
            return None
        label = self._label(module, name)
        candidate = self._candidates[key] = _Candidate(module, label)
        self._selection[label] = code
        self._codes[key] = code
        # Enable returns on the first invocation, including that invocation.
        self._monitoring.set_local_events(self.tool_id, code, self._monitoring.events.PY_RETURN)
        return candidate

    def _unwind_event(self, code, offset, exception):
        self._finish_python(code, offset, None, outcome="unwinds")

    def _finish_python(self, code, offset, value, *, outcome="returns"):
        if not self._running or threading.get_ident() != self._owner:
            return
        try:
            # Only returns are local. Unrelated exceptions have no stack entry.
            candidate = self._candidates.get(id(code))
            if candidate is None:
                return
            with self._lock:
                if not self._running:
                    return
                stack = self._states[0].stack
                if not stack or stack[-1][0] is not candidate:
                    self._unmatched += 1
                    return
                _, start = stack.pop()
                candidate.unwinds += outcome == "unwinds"
                clock = self._clock
                if clock is None:
                    return
                elapsed = clock() - start
                candidate.inclusive += elapsed
                candidate.exclusive += elapsed
                # Each selected child subtracts its duration exactly once,
                # including when parent and child are the same recursive body.
                if stack:
                    stack[-1][0].exclusive -= elapsed
        except Exception:
            self._callback_failed()

    def stop(self):
        super().stop()
        if not self._closed:
            return
        if self._result is not None:
            self._result["coverage"]["tool_released"] = self._released
            return
        self._result = self._summarize()
        # Only shortlisted code objects are needed for a focused replay.
        self._selection = {
            r["target"]: self._selection[r["target"]] for r in self._result["functions"]
        }
        self._candidates.clear()
        self._label_counts.clear()
        self._states.clear()

    def _summarize(self):
        coverage = {
            "tool_released": self._released,
            "candidates": len(self._candidates),
            "recorded_calls": self._events,
            "skipped_entries": self._skipped,
            "callback_errors": self._callback_errors,
            "open_frames": self._incomplete,
        }
        result = {
            "schema": "smonitor.call-discovery@1",
            "metric": self._metric,
            "coverage": coverage,
            "functions": [],
        }
        if not self._complete():
            return {
                **result,
                "status": "insufficient_evidence",
                "reason": self._reason or "observation_error",
            }
        costs = {item.label: item.totals(self._metric) for item in self._candidates.values()}
        result["functions"], result["omitted_functions"] = _rank(
            costs, None, self._metric, self._limit, targets=dict.fromkeys(costs, "python")
        )
        result["status"] = "available" if costs else "no_calls"
        return result

    def report(self):
        """Return a detached ranking with no code objects or thread identifiers."""
        if self._result is None:
            _invalid("report_requires_closed_scope")
        return deepcopy(self._result)

    def targets(self):
        """Return a fresh label-to-code selection for observe_calls in this process."""
        if self._result is None:
            _invalid("report_requires_closed_scope")
        return self._selection.copy()

    def write_html(self, output_path):
        """Write a new offline Sentinel page for the completed discovery."""
        from ._html_bottlenecks import render_discovery

        return render_discovery(self.report(), output_path)
