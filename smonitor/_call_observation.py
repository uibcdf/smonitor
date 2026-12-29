"""Bounded, opt-in CPython monitoring, exposed through smonitor.profiling."""

from __future__ import annotations

import gc
import inspect
import re
import sys
import threading
import time
from copy import deepcopy
from dataclasses import dataclass, field
from types import (
    BuiltinFunctionType,
    CodeType,
    FunctionType,
    MethodDescriptorType,
    MethodType,
    ModuleType,
)
from typing import Any, Mapping

from ._diagnostics import ObservationError

_ANY_RECEIVER = object()
_TARGET_LABEL = re.compile(r"[A-Za-z0-9_.:-]{1,64}")
# The first available clock is the default for offline ranking.
_MODE_CLOCKS = {"timings": ("wall", "cpu"), "wall": ("wall",), "cpu": ("cpu",), "counts": ()}


@dataclass(frozen=True)
class NativeCallTarget:
    """A builtin/descriptor call at an exact Python caller and optional receiver.

    ``function`` is the builtin or class method descriptor, e.g. ``list.append``.
    Receiver matching uses identity only. References are held during the scope
    and are never included in its report.
    """

    caller: Any = field(repr=False)
    function: Any = field(repr=False)
    receiver: Any = field(default=_ANY_RECEIVER, repr=False)


@dataclass
class _Target:
    label: str
    code: CodeType
    function: Any = None
    receiver: Any = _ANY_RECEIVER
    native: bool = False


@dataclass(slots=True)
class _Frame:
    key: int | tuple = 0
    target: int | None = None
    parent: _Frame | None = None
    wall: int = 0
    cpu: int = 0
    child_wall: int = 0
    child_cpu: int = 0


@dataclass(slots=True)
class _Thread:
    ident: int
    native_id: int
    rows: dict = field(default_factory=dict)
    stack: list = field(default_factory=list)
    frames: list[_Frame] = field(default_factory=list)
    pending: tuple | None = None
    overflow: int = 0


def _invalid(field_name):
    raise ObservationError("SMONITOR-OBSERVATION-INVALID", extra={"field": field_name})


def _code(target):
    if not isinstance(target, (FunctionType, MethodType, CodeType)):
        _invalid("synchronous_python_target")
    function = target.__func__ if isinstance(target, MethodType) else target
    code = function if isinstance(function, CodeType) else getattr(function, "__code__", None)
    if not isinstance(code, CodeType) or code.co_flags & (
        inspect.CO_GENERATOR | inspect.CO_COROUTINE | inspect.CO_ASYNC_GENERATOR
    ):
        _invalid("synchronous_python_target")
    return code


class _CallMonitor:
    """Common tool ownership, per-thread stack and clock accounting."""

    _global_starts = False

    def __init__(
        self,
        targets: Mapping[str, Any],
        *,
        identity: str = "code",
        threads: str = "current",
        mode: str = "timings",
        tool_id: int = 3,
        max_events: int = 100_000,
        max_threads: int = 64,
        max_depth: int = 128,
        track_dependencies: bool = False,
        workload_id: str | None = None,
    ):
        if type(track_dependencies) is not bool:
            _invalid("track_dependencies")
        if workload_id is not None:
            from ._profiling_policy import _valid_workload

            if not _valid_workload(workload_id):
                _invalid("workload_id")
        self._workload_id = workload_id
        # One aggregate per selected pair across threads, including scope roots.
        self._dependencies = {} if track_dependencies else None
        if identity not in ("code", "callable") or threads not in ("current", "all"):
            _invalid("identity_or_threads")
        if (
            not isinstance(mode, str)
            or mode not in _MODE_CLOCKS
            or type(tool_id) is not int
            or not 0 <= tool_id <= 5
        ):
            _invalid("mode_or_tool_id")
        self._track_wall = "wall" in _MODE_CLOCKS[mode]
        self._track_cpu = "cpu" in _MODE_CLOCKS[mode]
        for name, value, limit in (
            ("max_events", max_events, 10_000_000),
            ("max_threads", max_threads, 1024),
            ("max_depth", max_depth, 4096),
        ):
            if type(value) is not int or not 1 <= value <= limit:
                _invalid(name)
        if max_threads * max_depth > 65536:
            _invalid("stack_budget")
        self._targets = self._initial_targets(targets, identity)
        self.identity, self.threads, self.mode, self.tool_id = identity, threads, mode, tool_id
        self._max_events, self._max_threads, self._max_depth = max_events, max_threads, max_depth
        self._lock = threading.RLock()
        self._local = threading.local()
        self._states = []
        self._codes = {
            id(target.code): target.code for target in self._targets if not target.native
        }
        self._python = {
            id(target.code): i for i, target in enumerate(self._targets) if not target.native
        }
        # Targets keep these identities live until stop. Never hash a receiver
        # or invoke its equality methods. None denotes an unrestricted receiver.
        self._native, self._callables = {}, {}
        for i, target in enumerate(self._targets):
            if target.native:
                functions = self._native.setdefault(id(target.code), {})
            elif identity == "callable":
                functions = self._callables
            else:
                continue
            receivers = functions.setdefault(id(target.function), {})
            receiver = None if target.receiver is _ANY_RECEIVER else id(target.receiver)
            receivers[receiver] = i
        self._metadata = [
            {
                "label": t.label,
                "kind": "native" if t.native else "python",
                "caller_identity": "code" if t.native else None,
            }
            for t in self._targets
        ]
        self._name = f"smonitor.observe_calls.{id(self)}"
        self._started = self._running = self._closed = False
        self._events = self._callbacks = self._dropped = self._errors = self._unmatched = 0
        self._unknown_entries = self._incomplete = 0
        self._callback_errors = 0
        self._registered = []

    def _state(self):
        if not self._running:
            return None
        if self.threads == "current":
            if threading.get_ident() != self._owner:
                return None
            if self._states:
                return self._states[0]
        state = getattr(self._local, "state", None)
        if state is None:
            if len(self._states) >= self._max_threads:
                self._dropped += 1
                return None
            state = _Thread(threading.get_ident(), threading.get_native_id())
            self._local.state = state
            self._states.append(state)
        return state

    def _begin(self, state, key, index):
        depth = len(state.stack)
        if self._events >= self._max_events or state.overflow or depth >= self._max_depth:
            state.overflow += 1
            self._dropped += 1
            return
        self._events += 1
        # Reuse one slot per observed depth. Slots hold only monitor data.
        if depth == len(state.frames):
            state.frames.append(_Frame())
        frame = state.frames[depth]
        frame.key, frame.target = key, index
        parent = state.stack[-1] if depth else None
        # An unselected callable alias passes through its selected ancestor.
        frame.parent = parent.parent if parent is not None and parent.target is None else parent
        if self._track_wall:
            frame.child_wall = 0
            frame.wall = time.perf_counter_ns()
        if self._track_cpu:
            frame.child_cpu = 0
            frame.cpu = time.thread_time_ns()
        state.stack.append(frame)
        if index is not None:
            row = state.rows.get(index)
            if row is None:
                wall = 0 if self._track_wall else None
                cpu = 0 if self._track_cpu else None
                row = state.rows[index] = {
                    "calls": 0,
                    "returns": 0,
                    "unwinds": 0,
                    "inclusive_wall_ns": wall,
                    "selected_exclusive_wall_ns": wall,
                    "inclusive_thread_cpu_ns": cpu,
                    "selected_exclusive_thread_cpu_ns": cpu,
                }
            row["calls"] += 1

    def _end(self, state, key, outcome):
        if state.overflow:
            state.overflow -= 1
            return
        if not state.stack or state.stack[-1].key != key:
            self._unmatched += 1
            return
        frame = state.stack.pop()
        if frame.target is None:
            return
        row = state.rows[frame.target]
        row[outcome] += 1
        wall = time.perf_counter_ns() - frame.wall if self._track_wall else None
        cpu = time.thread_time_ns() - frame.cpu if self._track_cpu else None
        parent = frame.parent
        if wall is not None:
            row["inclusive_wall_ns"] += wall
            row["selected_exclusive_wall_ns"] += max(0, wall - frame.child_wall)
            if parent is not None:
                parent.child_wall += wall
        if cpu is not None:
            row["inclusive_thread_cpu_ns"] += cpu
            row["selected_exclusive_thread_cpu_ns"] += max(0, cpu - frame.child_cpu)
            if parent is not None:
                parent.child_cpu += cpu
        if self._dependencies is not None:
            pair = (parent.target if parent is not None else None, frame.target)
            edge = self._dependencies.get(pair)
            if edge is None:
                edge = self._dependencies[pair] = {
                    "calls": 0,
                    "unwinds": 0,
                    "inclusive_wall_ns": 0 if wall is not None else None,
                    "inclusive_thread_cpu_ns": 0 if cpu is not None else None,
                }
            edge["calls"] += 1
            edge["unwinds"] += outcome == "unwinds"
            if wall is not None:
                edge["inclusive_wall_ns"] += wall
            if cpu is not None:
                edge["inclusive_thread_cpu_ns"] += cpu

    def _callback_failed(self):
        self._errors += 1
        self._callback_errors += 1
        self._running = False

    @staticmethod
    def _match(functions, function, receiver):
        receivers = functions.get(id(function))
        if receivers is None:
            return None
        if None in receivers:
            return receivers[None]
        return receivers.get(id(receiver))

    def _call(self, code, offset, function, arg0, outcome=None):
        with self._lock:
            if not self._running:
                return
            self._callbacks += 1
            try:
                native = self._native.get(id(code)) if self._native else None
                fn_code = None
                if outcome is None and self._callables:
                    # isinstance can invoke __class__ on unrelated application
                    # objects. Only genuine Python methods and functions match.
                    bound = type(function) is MethodType
                    fn = function.__func__ if bound else function
                    if type(fn) is FunctionType:
                        body = fn.__code__
                        if id(body) in self._codes:
                            fn_code = body
                if native is None and fn_code is None:
                    return
                index = self._match(native, function, arg0) if native else None
                if outcome is not None and index is None:
                    return
                state = self._state()
                if state is None:
                    return
                if fn_code is not None:
                    receiver = function.__self__ if bound else arg0
                    state.pending = (fn_code, self._match(self._callables, fn, receiver))
                if index is not None:
                    key = (id(code), offset)
                    if outcome is None:
                        self._begin(state, key, index)
                    else:
                        self._end(state, key, outcome)
            except Exception:
                self._callback_failed()

    def _finish_native(self, code, offset, function, arg0, *, outcome="returns"):
        self._call(code, offset, function, arg0, outcome)

    def _raise_native(self, code, offset, function, arg0):
        self._call(code, offset, function, arg0, "unwinds")

    def _python_event(self, code, outcome):
        # Only PY_UNWIND is global. Count all delivered callbacks, including
        # unrelated unwinds, without allocating a thread state for those.
        with self._lock:
            if not self._running:
                return
            self._callbacks += 1
            try:
                key = id(code)
                index = self._python.get(key)
                if index is None:
                    return
                state = self._state()
                if state is None:
                    return
                if outcome is not None:
                    self._end(state, key, outcome)
                    return
                if self.identity == "callable":
                    if state.pending is None or state.pending[0] is not code:
                        self._unknown_entries += 1
                        index = None
                    else:
                        index = state.pending[1]
                    state.pending = None
                self._begin(state, key, index)
            except Exception:
                self._callback_failed()

    def _start(self, code, offset):
        self._python_event(code, None)

    def _finish_python(self, code, offset, value, *, outcome="returns"):
        self._python_event(code, outcome)

    def _unwind_event(self, code, offset, exception):
        self._python_event(code, "unwinds")

    def _python_callbacks(self, events):
        return {
            events.PY_START: self._start,
            events.PY_RETURN: self._finish_python,
            events.PY_UNWIND: self._unwind_event,
        }

    def __enter__(self):
        if self._started:
            _invalid("single_use_scope")
        monitoring = getattr(sys, "monitoring", None)
        if (
            sys.implementation.name != "cpython"
            or monitoring is None
            or (hasattr(sys, "_is_gil_enabled") and not sys._is_gil_enabled())
        ):
            raise ObservationError("SMONITOR-OBSERVATION-UNSUPPORTED")
        self._monitoring = monitoring
        if monitoring.get_tool(self.tool_id) is not None or monitoring.get_events(self.tool_id):
            raise ObservationError("SMONITOR-OBSERVATION-CONFLICT")
        self._owner = threading.get_ident()
        self._started = True
        events = monitoring.events
        callbacks = self._python_callbacks(events)
        global_events = events.PY_UNWIND
        if self._global_starts:
            global_events |= events.PY_START
        if self.identity == "callable" or self._native:
            callbacks[events.CALL] = self._call
            global_events |= events.CALL
        if self._native:
            callbacks[events.C_RETURN] = self._finish_native
            callbacks[events.C_RAISE] = self._raise_native
            global_events |= events.C_RETURN | events.C_RAISE
        try:
            monitoring.use_tool_id(self.tool_id, self._name)
        except ValueError:
            self._started = False
            raise ObservationError("SMONITOR-OBSERVATION-CONFLICT") from None
        try:
            for event, callback in callbacks.items():
                monitoring.register_callback(self.tool_id, event, callback)
                self._registered.append(event)
            self._wall_start, self._cpu_start = time.perf_counter_ns(), time.process_time_ns()
            self._gc_start = gc.get_stats()
            self._running = True
            for code in self._codes.values():
                monitoring.set_local_events(self.tool_id, code, events.PY_START | events.PY_RETURN)
            monitoring.set_events(self.tool_id, global_events)
        except BaseException as error:
            self.stop()
            if not isinstance(error, Exception):
                raise
            raise ObservationError(
                "SMONITOR-OBSERVATION-IO", extra={"operation": "tool_setup"}
            ) from None
        return self

    def _release_tool(self):
        monitoring = self._monitoring
        if monitoring.get_tool(self.tool_id) != self._name:
            self._errors += 1
            return False
        actions = [(monitoring.set_events, (self.tool_id, 0))]
        actions.extend(
            (monitoring.set_local_events, (self.tool_id, code, 0)) for code in self._codes.values()
        )
        actions.extend(
            (monitoring.register_callback, (self.tool_id, event, None))
            for event in self._registered
        )
        # Every cleanup boundary is attempted, including after an earlier error.
        for _ in range(2):
            failed = []
            for function, args in actions:
                try:
                    function(*args)
                except Exception:
                    self._errors += 1
                    failed.append((function, args))
            actions = failed
            if not actions:
                try:
                    monitoring.free_tool_id(self.tool_id)
                    return True
                except Exception:
                    self._errors += 1
        return False

    def stop(self):
        with self._lock:
            if not self._started:
                return
            if self._closed:
                if not self._released:
                    self._released = self._release_tool()
                    if self._released:
                        self._codes.clear()
                return
            self._running = False
            self._closed = True
            self._released = self._release_tool()
            try:
                wall, cpu = time.perf_counter_ns(), time.process_time_ns()
                self._wall_ns = wall - getattr(self, "_wall_start", wall)
                self._process_cpu_ns = cpu - getattr(self, "_cpu_start", cpu)
            except Exception:
                self._errors += 1
                self._wall_ns = self._process_cpu_ns = None
            try:
                end_gc = gc.get_stats()
                self._gc_delta = [
                    {
                        key: end.get(key, 0) - start.get(key, 0)
                        for key in ("collections", "collected", "uncollectable")
                    }
                    for start, end in zip(getattr(self, "_gc_start", end_gc), end_gc)
                ]
            except Exception:
                self._errors += 1
                self._gc_delta = None
            for state in self._states:
                self._incomplete += len(state.stack) + state.overflow
                state.stack.clear()
                state.frames.clear()
                state.pending = None
            self._targets.clear()
            if self._released:
                self._codes.clear()
            self._python.clear()
            self._native.clear()
            self._callables.clear()

    def __exit__(self, *exc):
        self.stop()
        return False

    def _complete(self):
        return not (
            self._errors
            or self._dropped
            or self._unmatched
            or self._unknown_entries
            or self._incomplete
        )


class CallObservation(_CallMonitor):
    """One finite selected-call scope. Use ``observe_calls`` to construct it."""

    @staticmethod
    def _initial_targets(targets, identity):
        if not isinstance(targets, Mapping) or not 1 <= len(targets) <= 64:
            _invalid("targets")
        selected_targets = []
        for label, target in targets.items():
            if type(label) is not str or _TARGET_LABEL.fullmatch(label) is None:
                _invalid("target_label")
            if isinstance(target, NativeCallTarget):
                if not isinstance(target.function, (BuiltinFunctionType, MethodDescriptorType)):
                    _invalid("native_function")
                function, receiver = target.function, target.receiver
                bound = getattr(function, "__self__", None)
                if bound is not None and not isinstance(bound, ModuleType):
                    if receiver is not _ANY_RECEIVER and receiver is not bound:
                        _invalid("native_receiver")
                    receiver = bound
                    function = inspect.getattr_static(type(bound), function.__name__, None)
                    if not isinstance(function, MethodDescriptorType):
                        _invalid("native_descriptor")
                selected = _Target(label, _code(target.caller), function, receiver, True)
            else:
                if not isinstance(target, (FunctionType, MethodType, CodeType)):
                    _invalid("python_function")
                if identity == "callable" and isinstance(target, CodeType):
                    _invalid("callable_identity")
                function = target.__func__ if isinstance(target, MethodType) else target
                receiver = target.__self__ if isinstance(target, MethodType) else _ANY_RECEIVER
                selected = _Target(label, _code(target), function, receiver)
            for previous in selected_targets:
                if selected.native != previous.native or selected.code is not previous.code:
                    continue
                if identity == "code" and not selected.native:
                    _invalid("duplicate_code")
                if selected.function is previous.function and (
                    selected.receiver is previous.receiver
                    or selected.receiver is _ANY_RECEIVER
                    or previous.receiver is _ANY_RECEIVER
                ):
                    _invalid("overlapping_targets")
            selected_targets.append(selected)
        return selected_targets

    def report(self):
        """Return bounded primitive aggregates after the scope has closed."""
        if not self._closed:
            _invalid("report_requires_closed_scope")
        with self._lock:
            optional = {}
            if self._workload_id is not None:
                optional["workload_id"] = self._workload_id
            if self._dependencies is not None:
                optional["dependencies"] = [
                    {
                        "parent": self._metadata[parent]["label"] if parent is not None else None,
                        "target": self._metadata[target]["label"],
                        **row,
                    }
                    for (parent, target), row in self._dependencies.items()
                ]
            return deepcopy(
                {
                    "schema": "smonitor.call-observation@1",
                    **optional,
                    "backend": "cpython.sys.monitoring",
                    "identity": self.identity,
                    "thread_scope": self.threads,
                    "mode": self.mode,
                    "status": "observed" if self._complete() else "incomplete",
                    "callback_errors": self._callback_errors,
                    "observation_errors": self._errors,
                    "tool_released": self._released,
                    "callbacks": self._callbacks,
                    "dropped_entries": self._dropped,
                    "unmatched_exits": self._unmatched,
                    "unattributed_entries": self._unknown_entries,
                    "open_frames_at_stop": self._incomplete,
                    "scope_wall_ns": self._wall_ns,
                    "scope_process_cpu_ns": self._process_cpu_ns,
                    "gc_counters_delta": self._gc_delta,
                    "gc_elapsed_ns": None,
                    "targets": self._metadata,
                    "threads": [
                        {
                            "sequence": n,
                            "python_thread_id": s.ident,
                            "native_thread_id": s.native_id,
                            "targets": {
                                self._metadata[i]["label"]: row for i, row in s.rows.items()
                            },
                        }
                        for n, s in enumerate(self._states)
                    ],
                }
            )


def observe_calls(targets: Mapping[str, Any], **options) -> CallObservation:
    """Observe selected synchronous calls without replacing their identities.

    CPython 3.12–3.14 with the GIL is supported. Code selection aggregates every
    callable sharing the selected code. Callable selection additionally needs
    Python CALL events. The scope retains no frames, argument/return payloads or
    exception objects. Set ``mode`` to ``"wall"`` or ``"cpu"`` to collect just
    elapsed or thread CPU time per call, ``"counts"`` to skip both or
    ``"timings"`` (default) for both. Timings include monitoring overhead.
    """
    return CallObservation(targets, **options)
