"""Opt-in discovery of synchronous Python calls in approved namespaces."""

from __future__ import annotations

import inspect
import re
import sys
import threading
from copy import deepcopy

from ._bottlenecks import _rank
from ._call_observation import _CallMonitor, _invalid
from ._diagnostics import ObservationError
from .core.capture import get_capture_policy

_MODULE = re.compile(r"[A-Za-z_]\w*(?:\.[A-Za-z_]\w*)*", re.ASCII)
_UNSUPPORTED = inspect.CO_COROUTINE | inspect.CO_ASYNC_GENERATOR | inspect.CO_GENERATOR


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
        self._max_candidates = max_candidates
        self._labels = []
        self._label_counts = {}
        self._origins = {}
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

    def _start_event(self, code, offset):
        if not self._running or threading.get_ident() != self._owner:
            return
        try:
            # functools.wraps can copy __module__ from a different package.
            # Read only the defining namespace name. Never retain a frame.
            module = dict.get(sys._getframe(1).f_globals, "__name__")
            if type(module) is not str or (
                module not in self._packages and not module.startswith(self._prefixes)
            ):
                if id(code) in self._python:
                    self._interrupt("ambiguous_code")
                return
            if module in (__name__, _CallMonitor.__module__):
                return
            self._dispatch(self._discover, code, module)
        except Exception:
            self._callback_errors += 1
            self._errors += 1
            self._running = False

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

    def _discover(self, code, module):
        policy = get_capture_policy()
        if not policy.inherited_context or not policy.extra:
            self._interrupt("capture_restricted")
            return
        state = self._state()
        index = self._python.get(id(code))
        if index is None:
            name = code.co_qualname.replace(".<locals>.", ".")
            if (
                not code.co_flags & inspect.CO_OPTIMIZED
                or code.co_flags & _UNSUPPORTED
                or not _MODULE.fullmatch(module)
                or not _MODULE.fullmatch(name)
            ):
                self._skipped += 1
                return
            if len(self._labels) >= self._max_candidates:
                self._interrupt("candidate_limit")
                return
            label = self._label(module, name)
            index = len(self._labels)
            self._labels.append(label)
            self._selection[label] = code
            self._python[id(code)] = index
            self._codes[id(code)] = code
            self._origins[id(code)] = module
            # Enable returns on the first invocation, including that invocation.
            self._monitoring.set_local_events(self.tool_id, code, self._monitoring.events.PY_RETURN)
        elif self._origins[id(code)] != module:
            self._interrupt("ambiguous_code")
            return
        if self._events >= self._max_events:
            self._interrupt("event_limit")
        elif len(state.stack) >= self._max_depth:
            self._interrupt("depth_limit")
        else:
            self._begin(state, ("python", id(code)), index)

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
        self._labels.clear()
        self._label_counts.clear()
        self._origins.clear()
        self._states.clear()

    def _summarize(self):
        coverage = {
            "tool_released": self._released,
            "candidates": len(self._labels),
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
        costs = {self._labels[i]: row for state in self._states for i, row in state.rows.items()}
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
