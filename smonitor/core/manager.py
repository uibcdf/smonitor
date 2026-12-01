from __future__ import annotations

# `dataclasses` below already imports `inspect`, so naming it here costs no
# extra import time. It is used once, at the bottom of this module, to derive
# the set of configuration keywords from the signature that defines them.
import inspect
import re
import threading
import warnings
from array import array
from collections import OrderedDict, deque
from contextlib import contextmanager
from contextvars import ContextVar
from copy import deepcopy
from dataclasses import dataclass, replace
from datetime import datetime, timezone
from itertools import islice
from operator import index
from pathlib import Path
from sys import maxsize
from time import monotonic
from typing import Any, Dict, Iterable, List, Optional

from .._diagnostics import CODES as INTERNAL_CODES
from ..handlers.console import ConsoleHandler
from ..policy.engine import PolicyEngine
from ..validation import validate_event
from .capture import (
    DETAILED,
    _deferred_summary_scope,
    capture_facts,
    capture_key,
    capture_state,
    derived_metadata,
    diagnostic_scope,
    get_capture_policy,
    safe_metadata_template,
)
from .context import get_context
from .fingerprint import build_event_fingerprint
from .human_summary import build_human_summary
from .identifiers import new_identifier
from .runtime import set_signals_enabled

_LEVEL_ORDER = {
    "DEBUG": 10,
    "INFO": 20,
    "WARNING": 30,
    "ERROR": 40,
    "CRITICAL": 50,
}

_DuplicateKey = tuple[str, str, str, str | None]
_PendingSummary = tuple[Dict[str, Any], Dict[str, Any]]
_DUPLICATE_GROUP_LIMIT = 1024
_COALESCED_WARNING_CODE = "SMONITOR-WARNING-COALESCED"
_DUPLICATE_SUMMARY_CODE = "SMONITOR-EVENT-DUPLICATE-SUMMARY"
_DEFERRED_SUMMARY_CODES = frozenset({_COALESCED_WARNING_CODE, _DUPLICATE_SUMMARY_CODE})
_COALESCED_WARNING_RETRY_FIELDS = (
    "retry_attempt",
    "retry_max",
    "retry_exhausted",
    "retry_delay_s",
    "failure_class",
    "last_failure_reason",
    "cause_exception_type",
    "cause_code",
    "causal_chain",
)

# Optional in-process consumers observe normalized events independently of
# routing, so a test's configure(handlers=[]) cannot detach a pytest bridge.
_EVENT_OBSERVERS: List[Any] = []

# Dispatch is synchronous. Track the active callback instances on each thread.
_DISPATCH_LOCAL = threading.local()


@dataclass
class _EmissionReceipt:
    claimed: bool = False
    accepted: bool = False


_EMISSION_RECEIPT: ContextVar[Optional[_EmissionReceipt]] = ContextVar(
    "smonitor_emission_receipt", default=None
)


@contextmanager
def _capture_emission_admission():
    """Observe one call's admission without changing the public event payload.

    Acceptance means the manager admitted the event to aggregation/routing;
    it does not certify handler delivery or complete retained history.
    """
    receipt = _EmissionReceipt()
    token = _EMISSION_RECEIPT.set(receipt)
    try:
        yield receipt
    finally:
        _EMISSION_RECEIPT.reset(token)


def _add_event_observer(observer: Any) -> None:
    if observer not in _EVENT_OBSERVERS:
        _EVENT_OBSERVERS.append(observer)


def _remove_event_observer(observer: Any) -> None:
    if observer in _EVENT_OBSERVERS:
        _EVENT_OBSERVERS.remove(observer)


_TEMPLATE_FIELD = re.compile(
    r"\{(?P<name>[A-Za-z_][A-Za-z0-9_]*)(?:!(?P<conversion>[rsa]))?(?::(?P<spec>[^{}]+))?\}"
)


def _format_template(template: str, fields: Dict[str, Any]) -> str:
    def replace(match: re.Match[str]) -> str:
        name = match.group("name")
        if name not in fields:
            return match.group(0)
        value = fields[name]
        conversion = match.group("conversion")
        if conversion == "r":
            value = repr(value)
        elif conversion == "s":
            value = str(value)
        elif conversion == "a":
            value = ascii(value)
        try:
            return format(value, match.group("spec") or "")
        except (TypeError, ValueError):
            return match.group(0)

    return _TEMPLATE_FIELD.sub(replace, template)


#: How each profile resolves a catalog message when its own field is absent.
#:
#: Only the profile's own field was consulted for `user`, `qa` and `agent`, so an
#: entry defining `user_message` alone — the shape the README, the shipped
#: template and section 1 of the canonical guide all show — rendered an *empty*
#: message under every profile but `user`. Measured across the ecosystem on
#: 2026-09-06: ArgDigest and PyUnitWizard emitted no message at all under `qa`
#: and `agent`, DepDigest under `agent`. That is the `agent` profile, whose
#: whole purpose is machine triage, arriving with nothing to triage.
#:
#: The two libraries that were unaffected were unaffected because each had built
#: its own workaround for this: MolSysMT writes all four fields by hand (301
#: distinct texts, so its variants are real editorial work rather than copies),
#: MolSysViewer fans one template across every field in `_code_entry`. Both
#: workarounds become optional once the chain below exists.
#:
#: Each chain prefers the profile's own field, then the nearest audience, and
#: ends at the `user_*` field, which is the one every published example defines.
#: The invariant: an entry that defines any message field renders empty in no
#: profile. A profile whose own field is present is unaffected, so no working
#: configuration changes.
_MESSAGE_FALLBACKS: Dict[str, tuple[str, ...]] = {
    "user": ("user_message", "message", "dev_message", "qa_message", "agent_message"),
    "dev": ("dev_message", "message", "qa_message", "agent_message", "user_message"),
    "debug": ("dev_message", "message", "qa_message", "agent_message", "user_message"),
    "qa": ("qa_message", "dev_message", "message", "agent_message", "user_message"),
    "agent": ("agent_message", "dev_message", "message", "qa_message", "user_message"),
}

#: The same rule for hints. There is no generic `hint` field to sit in the
#: middle — `extra["hint"]` is a different thing, carried per event — so these
#: chains run over the four profile fields alone. The `qa` and `agent` chains
#: already fell back to `dev_hint`; that precedence is preserved.
_HINT_FALLBACKS: Dict[str, tuple[str, ...]] = {
    "user": ("user_hint", "dev_hint", "qa_hint", "agent_hint"),
    "dev": ("dev_hint", "qa_hint", "agent_hint", "user_hint"),
    "debug": ("dev_hint", "qa_hint", "agent_hint", "user_hint"),
    "qa": ("qa_hint", "dev_hint", "agent_hint", "user_hint"),
    "agent": ("agent_hint", "dev_hint", "qa_hint", "user_hint"),
}

#: An unknown profile is treated as `dev`, as it was before these tables.
_DEFAULT_PROFILE = "dev"


def _first_present(meta: Dict[str, Any], fields: Iterable[str]) -> Optional[str]:
    for field in fields:
        value = meta.get(field)
        if value:
            return value
    return None


def _level_value(level: str) -> int:
    return _LEVEL_ORDER.get(str(level).upper(), _LEVEL_ORDER["INFO"])


def _is_silenced_source(source: Optional[str], prefixes: Iterable[str]) -> bool:
    if source:
        for prefix in prefixes:
            if source == prefix or source.startswith(prefix + "."):
                return True
    return False


def _top_items(mapping: Dict[str, int], limit: int = 5) -> List[Dict[str, Any]]:
    ordered = sorted(mapping.items(), key=lambda item: (-item[1], item[0]))
    return [{"key": key, "count": count} for key, count in ordered[:limit]]


def _serialize_timeline(entries: Iterable[Dict[str, Any]]) -> List[Dict[str, Any]]:
    return [{**entry, "timestamp": entry["timestamp"].isoformat()} for entry in entries]


@dataclass(frozen=True)
class ManagerConfig:
    level: str = "WARNING"
    theme: str = "plain"
    capture_warnings: bool = True
    capture_logging: bool = True
    trace_depth: int = 3
    show_traceback: bool = False
    profile: str = "user"
    capture_exceptions: bool = False
    args_summary: bool = False
    profiling: bool = False
    strict_signals: bool = False
    strict_schema: bool = False
    enabled: bool = True
    profiling_buffer_size: int = 1000
    profiling_hooks: tuple[Any, ...] | None = None
    profiling_sample_rate: float = 1.0
    event_buffer_size: int = 0
    silence: tuple[str, ...] = ()
    handler_error_threshold: int = 0
    slow_signal_ms: float = 0.0
    slow_signal_level: str = "INFO"
    warning_coalesce_window_s: float = 0.0
    duplicate_policy: str = "off"
    duplicate_every_n: int = 0
    profiling_max_series: int = 0

    def __post_init__(self) -> None:
        if type(self.profiling_max_series) is not int or self.profiling_max_series < 0:
            raise ValueError(INTERNAL_CODES["SMONITOR-CONFIG-PROFILING-SERIES-INVALID"]["message"])
        if self.profiling_hooks is not None:
            object.__setattr__(self, "profiling_hooks", tuple(self.profiling_hooks))
        object.__setattr__(self, "silence", tuple(self.silence))


_TIMING_SAMPLE_LIMIT = 1024


@dataclass(slots=True)
class _TimingSeries:
    """Session totals and a recent window for one timing key."""

    samples: array
    max_ms: float
    count: int = 1
    series_limited: bool = False

    def append(self, duration_ms: float) -> None:
        if self.count < _TIMING_SAMPLE_LIMIT:
            self.samples.append(duration_ms)
        else:
            self.samples[self.count % _TIMING_SAMPLE_LIMIT] = duration_ms
        self.count += 1
        if duration_ms > self.max_ms:
            self.max_ms = duration_ms


class Manager:
    def __init__(self) -> None:
        self._config = ManagerConfig()
        self._handlers: List[Any] = []
        self._policy = PolicyEngine()
        self._codes: Dict[str, Dict[str, Any]] = {}
        self._signals: Dict[str, Dict[str, Any]] = {}
        self._catalog_lock = threading.RLock()
        self._providers: Dict[str, Dict[str, Any]] = {}
        self._configured_packages: set[str] = set()
        self._policy_configured = False
        self._shown_user_warning_codes: set[str] = set()
        self._user_warning_lock = threading.Lock()
        self._counts = {
            "calls_total": 0,
            "warnings_total": 0,
            "errors_total": 0,
        }
        self._handler_errors: Dict[str, int] = {}
        self._profiling_lock = threading.RLock()
        self._timings: Dict[str, _TimingSeries] = {}
        self._profiling_omitted_records = 0
        self._timeline: deque[Dict[str, Any]] = deque()
        self._event_buffer_lock = threading.RLock()
        self._event_buffer: deque[Dict[str, Any]] = deque(maxlen=0)
        self._event_buffer_generation = 0
        self._runtime_warnings: List[str] = []
        self._degraded_handlers_announced: set[str] = set()
        self._warning_coalesce_state: OrderedDict[str, Dict[str, Any]] = OrderedDict()
        self._warning_coalesce_lock = threading.RLock()
        self._warning_coalesce_peak = 0
        self._coalesced_warning_summaries: deque[Dict[str, Any]] = deque(maxlen=20)
        self._duplicate_state: OrderedDict[_DuplicateKey, Dict[str, Any]] = OrderedDict()
        self._duplicate_lock = threading.RLock()
        self._duplicate_summaries: deque[Dict[str, Any]] = deque(maxlen=20)
        self._redundant_conversions_by_callsite: Dict[str, int] = {}
        self._redundant_conversions_recent: List[Dict[str, Any]] = []
        self._session_id = new_identifier()
        self._run_id = new_identifier()
        self._default_correlation_id: Optional[str] = None

    def _apply_config_dict(self, data: Dict[str, Any]) -> None:
        """Applies a configuration dictionary (e.g. from _smonitor.py) to the manager."""
        config_block = data.get("SMONITOR", {})
        self.configure(
            level=config_block.get("level"),
            theme=config_block.get("theme"),
            capture_warnings=config_block.get("capture_warnings"),
            capture_logging=config_block.get("capture_logging"),
            capture_exceptions=config_block.get("capture_exceptions"),
            trace_depth=config_block.get("trace_depth"),
            show_traceback=config_block.get("show_traceback"),
            args_summary=config_block.get("args_summary"),
            profiling=config_block.get("profiling"),
            profiling_buffer_size=config_block.get("profiling_buffer_size"),
            profiling_max_series=config_block.get("profiling_max_series"),
            strict_signals=config_block.get("strict_signals"),
            strict_schema=config_block.get("strict_schema"),
            enabled=config_block.get("enabled"),
            event_buffer_size=config_block.get("event_buffer_size"),
            silence=config_block.get("silence"),
            handler_error_threshold=config_block.get("handler_error_threshold"),
            slow_signal_ms=config_block.get("slow_signal_ms"),
            slow_signal_level=config_block.get("slow_signal_level"),
            warning_coalesce_window_s=config_block.get("warning_coalesce_window_s"),
            duplicate_policy=config_block.get("duplicate_policy"),
            duplicate_every_n=config_block.get("duplicate_every_n"),
        )
        if profile := data.get("PROFILE"):
            self.configure(profile=profile)
        if routes := data.get("ROUTES"):
            self.configure(routes=routes)
        if filters := data.get("FILTERS"):
            self.configure(filters=filters)
        if codes := data.get("CODES"):
            self.configure(codes=codes)
        if signals := data.get("SIGNALS"):
            self.configure(signals=signals)

    @property
    def config(self) -> ManagerConfig:
        return self._config

    @property
    def enabled(self) -> bool:
        return self._config.enabled

    @enabled.setter
    def enabled(self, value: bool) -> None:
        with self._profiling_lock:
            self._config = replace(self._config, enabled=bool(value))
            set_signals_enabled(self._config.enabled)

    def configure(
        self,
        *,
        level: Optional[str] = None,
        theme: Optional[str] = None,
        capture_warnings: Optional[bool] = None,
        capture_logging: Optional[bool] = None,
        capture_exceptions: Optional[bool] = None,
        trace_depth: Optional[int] = None,
        show_traceback: Optional[bool] = None,
        profile: Optional[str] = None,
        handlers: Optional[Iterable[Any]] = None,
        routes: Optional[List[Dict[str, Any]]] = None,
        filters: Optional[List[Dict[str, Any]]] = None,
        args_summary: Optional[bool] = None,
        profiling: Optional[bool] = None,
        codes: Optional[Dict[str, Dict[str, Any]]] = None,
        signals: Optional[Dict[str, Dict[str, Any]]] = None,
        strict_signals: Optional[bool] = None,
        strict_schema: Optional[bool] = None,
        enabled: Optional[bool] = None,
        profiling_buffer_size: Optional[int] = None,
        profiling_max_series: Optional[int] = None,
        profiling_hooks: Optional[List[Any]] = None,
        profiling_sample_rate: Optional[float] = None,
        event_buffer_size: Optional[int] = None,
        config_path: Optional[str | Path] = None,
        silence: Optional[List[str]] = None,
        handler_error_threshold: Optional[int] = None,
        slow_signal_ms: Optional[float] = None,
        slow_signal_level: Optional[str] = None,
        warning_coalesce_window_s: Optional[float] = None,
        duplicate_policy: Optional[str] = None,
        duplicate_every_n: Optional[int] = None,
        run_id: Optional[str] = None,
        session_id: Optional[str] = None,
        correlation_id: Optional[str] = None,
    ) -> None:
        if config_path is not None:
            from ..config.discovery import discover_config, load_config_from_path

            p = Path(config_path)
            data = load_config_from_path(p) if p.is_file() else discover_config(p)
            if data:
                # Apply discovery data first, so manual args can override them below
                self._apply_config_dict(data)

        config_updates = {
            name: value
            for name, value in (
                ("level", level),
                ("theme", theme),
                ("capture_warnings", capture_warnings),
                ("capture_logging", capture_logging),
                ("capture_exceptions", capture_exceptions),
                ("trace_depth", trace_depth),
                ("show_traceback", show_traceback),
                ("profile", profile),
                ("args_summary", args_summary),
                ("profiling", profiling),
                ("strict_signals", strict_signals),
                ("strict_schema", strict_schema),
                ("enabled", bool(enabled) if enabled is not None else None),
                ("profiling_buffer_size", profiling_buffer_size),
                ("profiling_max_series", profiling_max_series),
                ("profiling_hooks", profiling_hooks),
                ("profiling_sample_rate", profiling_sample_rate),
                ("event_buffer_size", event_buffer_size),
                ("silence", silence),
                ("handler_error_threshold", handler_error_threshold),
                ("slow_signal_ms", slow_signal_ms),
                ("slow_signal_level", slow_signal_level),
                ("warning_coalesce_window_s", warning_coalesce_window_s),
                ("duplicate_policy", duplicate_policy),
                ("duplicate_every_n", duplicate_every_n),
            )
            if value is not None
        }
        if config_updates:
            with self._event_buffer_lock, self._profiling_lock:
                config = replace(self._config, **config_updates)
                if event_buffer_size is not None:
                    self._resize_event_buffer(config.event_buffer_size)
                if profiling_buffer_size is not None:
                    if profiling_buffer_size <= 0:
                        self._timeline.clear()
                    else:
                        while len(self._timeline) > profiling_buffer_size:
                            self._timeline.popleft()
                if profiling_max_series and len(self._timings) > profiling_max_series:
                    for _ in range(len(self._timings) - profiling_max_series):
                        _, removed = self._timings.popitem()
                        self._profiling_omitted_records += removed.count
                    self._timeline = deque(
                        entry for entry in self._timeline if entry["key"] in self._timings
                    )
                self._config = config
        with self._catalog_lock:
            if codes is not None:
                self._codes = codes
            if signals is not None:
                self._signals = signals
        if enabled is not None:
            with self._profiling_lock:
                set_signals_enabled(self._config.enabled)
        if run_id is not None:
            self._run_id = run_id
        if session_id is not None:
            self._session_id = session_id
        if correlation_id is not None:
            self._default_correlation_id = correlation_id

        if handlers is not None:
            self._handlers = list(handlers)
        elif not self._handlers:
            # Automatic setup of default console handler
            self._setup_default_handler()

        if routes is not None:
            self._policy.set_routes(routes)
        if filters is not None:
            self._policy.set_filters(filters)

        # Enable/disable emitters based on config
        from ..emitters.exceptions import disable_exceptions, enable_exceptions
        from ..emitters.logging import disable_logging, enable_logging
        from ..emitters.warnings import disable_warnings, enable_warnings

        if self._config.capture_logging:
            enable_logging(capture_warnings=self._config.capture_warnings)
            if self._config.capture_warnings:
                disable_warnings()
            else:
                enable_warnings()
        else:
            disable_logging()
            if self._config.capture_warnings:
                enable_warnings()
            else:
                disable_warnings()
        if self._config.capture_exceptions:
            enable_exceptions()
        else:
            disable_exceptions()
        self._policy_configured = True

    def _setup_default_handler(self) -> None:
        """Internal helper to setup the best available console handler based on theme."""
        if self._config.theme == "rich":
            try:
                from ..handlers.console import RichConsoleHandler

                self._handlers = [RichConsoleHandler()]
                return
            except (ImportError, Exception):
                pass

        from ..handlers.console import ConsoleHandler

        self._handlers = [ConsoleHandler()]

    def add_handler(self, handler: Any) -> None:
        self._handlers.append(handler)

    def remove_handler(self, handler: Any) -> None:
        if handler in self._handlers:
            self._handlers.remove(handler)

    def record_call(self) -> None:
        self._counts["calls_total"] += 1

    def record_redundant_conversion(
        self,
        callsite: str,
        *,
        form_in: Optional[str] = None,
        to_unit: Optional[str] = None,
        to_form: Optional[str] = None,
        to_type: Optional[str] = None,
    ) -> None:
        """Record a no-op conversion when caller and extra capture are permitted."""
        if not self.enabled:
            return
        policy = get_capture_policy()
        if not (policy.inherited_context and policy.extra):
            return

        key = callsite or "unknown"
        self._redundant_conversions_by_callsite[key] = (
            self._redundant_conversions_by_callsite.get(key, 0) + 1
        )
        self._redundant_conversions_recent.append(
            {
                "callsite": key,
                "form_in": form_in,
                "to_unit": to_unit,
                "to_form": to_form,
                "to_type": to_type,
                "timestamp": datetime.now(timezone.utc).isoformat(),
            }
        )
        self._redundant_conversions_recent = self._redundant_conversions_recent[-20:]

    def record_timing(
        self,
        key: str,
        duration_ms: float,
        *,
        span: bool = False,
        meta: Optional[Dict[str, Any]] = None,
        tags: Optional[List[str]] = None,
    ) -> None:
        if not get_capture_policy().extra:
            meta = capture_facts()
            tags = None
        with self._profiling_lock:
            series = self._timings.get(key)
            if series is None:
                limit = self._config.profiling_max_series
                if limit and len(self._timings) >= limit:
                    self._profiling_omitted_records += 1
                    return
                self._timings[key] = _TimingSeries(
                    array("d", [duration_ms]),
                    duration_ms,
                    series_limited=self._profiling_omitted_records > 0,
                )
            else:
                series.append(duration_ms)
            size = self._config.profiling_buffer_size
            if size <= 0:
                return
            entry = {
                "key": key,
                "duration_ms": duration_ms,
                "timestamp": datetime.now(timezone.utc),
            }
            if span:
                entry["span"] = True
            if meta:
                entry["meta"] = meta
            if tags:
                entry["tags"] = list(tags)
            self._timeline.append(entry)
            if len(self._timeline) > size:
                self._timeline.popleft()

    def resolve(
        self,
        message: Optional[str] = None,
        *,
        code: Optional[str] = None,
        extra: Optional[Dict[str, Any]] = None,
        profile: Optional[str] = None,
        safe_extra: Optional[Dict[str, Any]] = None,
    ) -> tuple[str, Optional[str]]:
        """Resolves a message and hint from code/template without emitting an event."""
        policy = get_capture_policy()
        facts = capture_facts(safe_extra)
        resolved_msg, hint, _ = self._resolve_message_and_hint(
            (message or "") if policy.exception_text else "",
            code,
            {**(extra or {}), **facts} if policy.extra else facts,
            profile=profile,
            safe_extra=safe_extra,
        )
        return resolved_msg, hint

    def _resolve_message_and_hint(
        self,
        message: str,
        code: Optional[str],
        extra: Dict[str, Any],
        *,
        profile=None,
        safe_extra=None,
    ) -> tuple[str, Optional[str], Optional[Dict[str, Any]]]:
        """Internal helper to resolve profile-based messages and hints."""
        code_meta = (self._codes.get(code) or INTERNAL_CODES.get(code)) if code else None
        if not isinstance(code_meta, dict):
            # A `CODES` entry that is not a mapping -- a code pointing straight at
            # a string is the common shape -- used to reach `.get` and raise
            # `AttributeError` from inside `resolve()`. A malformed catalog must
            # degrade to an uncoded diagnostic, never take down the call that was
            # trying to report a problem. `validate_project_config` already names
            # the entry, and `strict_config` still refuses to start on it.
            code_meta = None
        profile = self._config.profile if profile is None else profile
        if not get_capture_policy().exception_text:
            from string import Formatter

            facts = capture_facts(safe_extra)
            template = None
            hint = None
            if code_meta:
                audience = profile if profile in {"user", "dev", "qa", "agent"} else "dev"
                messages = code_meta.get("metadata_messages")
                hints = code_meta.get("metadata_hints")
                audience_template = messages.get(audience) if type(messages) is dict else None
                audience_hint = hints.get(audience) if type(hints) is dict else None
                template = (
                    (
                        audience_template
                        if audience_template and safe_metadata_template(audience_template)
                        else None
                    )
                    or code_meta.get("metadata_message")
                    or _first_present(
                        code_meta,
                        _MESSAGE_FALLBACKS.get(profile, _MESSAGE_FALLBACKS[_DEFAULT_PROFILE]),
                    )
                )
                hint = (
                    audience_hint
                    if audience_hint and safe_metadata_template(audience_hint)
                    else None
                ) or code_meta.get("metadata_hint")
            fallback = INTERNAL_CODES["SMONITOR-METADATA-ONLY"]["message"]

            def render(value, default):
                if type(value) is not str:
                    return default
                try:
                    # Only simple approved fields: no attribute/index traversal.
                    if any(
                        field is not None and field not in facts
                        for _, field, _, _ in Formatter().parse(value)
                    ):
                        return default
                    return value.format_map(facts)
                except (ValueError, KeyError, TypeError, OverflowError):
                    return default

            return render(template, fallback), render(hint, None), code_meta
        if code_meta and (message is None or message == ""):
            message = (
                _first_present(
                    code_meta,
                    _MESSAGE_FALLBACKS.get(profile, _MESSAGE_FALLBACKS[_DEFAULT_PROFILE]),
                )
                or ""
            )

        # Interpolate message using extra fields if templated
        if message and "{" in message:
            message = _format_template(message, extra)

        hint = None
        if code_meta:
            hint = _first_present(
                code_meta,
                _HINT_FALLBACKS.get(profile, _HINT_FALLBACKS[_DEFAULT_PROFILE]),
            )

        if hint and "{" in hint:
            hint = _format_template(hint, extra)

        return message, hint, code_meta

    def _coalesce_warning_key(self, event: Dict[str, Any]) -> str:
        extra = event.get("extra") or {}
        parts = [
            str(event.get("code") or ""),
            str(event.get("source") or ""),
            str(extra.get("resource") or ""),
            str(extra.get("caller") or ""),
            str(event.get("message") or ""),
        ]
        return "|".join(parts) + capture_key()

    def _build_coalesced_warning_summary(self, state: Dict[str, Any]) -> Dict[str, Any]:
        return {
            "code": state.get("code"),
            "source": state.get("source"),
            "resource": state.get("resource"),
            "caller": state.get("caller"),
            "suppressed_count": state.get("count", 0),
            "total_occurrences": state.get("count", 0) + 1,
            "message": state.get("message"),
            "last_message": state.get("message"),
            "retry_attempt": state.get("retry_attempt"),
            "retry_max": state.get("retry_max"),
            "retry_exhausted": state.get("retry_exhausted"),
            "retry_delay_s": state.get("retry_delay_s"),
            "failure_class": state.get("failure_class"),
            "last_failure_reason": state.get("last_failure_reason"),
            "cause_exception_type": state.get("cause_exception_type"),
            "cause_code": state.get("cause_code"),
            "causal_chain": state.get("causal_chain"),
        }

    def _duplicate_policy_key(self, event: Dict[str, Any]) -> _DuplicateKey | None:
        code = event.get("code")
        if code in _DEFERRED_SUMMARY_CODES:
            return None
        fingerprint = event.get("fingerprint")
        if not fingerprint:
            return None
        message = None
        if not code and get_capture_policy().exception_text:
            text = event.get("message")
            if type(text) is str:
                message = text
        return fingerprint, event["level"], capture_key(), message

    def _emit_deferred_summary(self, state, level, message, code, summary):
        with _deferred_summary_scope(state["_capture"]):
            approved = None
            if not get_capture_policy().extra:
                approved = derived_metadata(
                    {
                        key: summary[key]
                        for key in (
                            "suppressed_count",
                            "total_occurrences",
                            "fingerprint",
                            "policy",
                        )
                        if key in summary
                    }
                )
            self.emit(
                level,
                message,
                source=summary.get("source"),
                category="diagnostics",
                code=code,
                extra=summary,
                safe_extra=approved,
            )

    def _build_duplicate_summary(self, state: Dict[str, Any]) -> Dict[str, Any]:
        return {
            "fingerprint": state.get("fingerprint"),
            "policy": state.get("policy"),
            "code": state.get("code"),
            "source": state.get("source"),
            "level": state.get("level"),
            "total_occurrences": state.get("count", 0),
            "suppressed_count": state.get("suppressed_count", 0),
            "last_message": state.get("last_message"),
        }

    def _finalize_duplicate_summary(self, state: Dict[str, Any]) -> Dict[str, Any] | None:
        if state["suppressed_count"] <= 0:
            return None
        summary = self._build_duplicate_summary(state)
        self._duplicate_summaries.append(summary)
        state["suppressed_count"] = 0
        return summary

    def _emit_duplicate_summary(self, state: Dict[str, Any], summary: Dict[str, Any]) -> None:
        self._emit_deferred_summary(
            state,
            summary.get("level") or "INFO",
            INTERNAL_CODES[_DUPLICATE_SUMMARY_CODE]["message"],
            _DUPLICATE_SUMMARY_CODE,
            summary,
        )

    def flush_duplicate_summaries(self) -> List[Dict[str, Any]]:
        finalized: list[_PendingSummary] = []
        with self._duplicate_lock:
            for state in self._duplicate_state.values():
                summary = self._finalize_duplicate_summary(state)
                if summary is not None:
                    finalized.append((state, summary))
        for state, summary in finalized:
            self._emit_duplicate_summary(state, summary)
        return [summary for _, summary in finalized]

    def _maybe_apply_duplicate_policy(self, event: Dict[str, Any]) -> bool:
        config = self._config
        policy = config.duplicate_policy
        if policy not in {"emit_summary", "emit_every_n"}:
            return False
        every_n = config.duplicate_every_n
        if policy == "emit_every_n" and every_n <= 1:
            return False
        key = self._duplicate_policy_key(event)
        if key is None:
            return False
        evicted = None
        with self._duplicate_lock:
            groups = self._duplicate_state
            state = groups.get(key)
            if state is not None:
                state["count"] += 1
                state["last_message"] = event.get("message")
                state["code"] = event.get("code")
                state["source"] = event.get("source")
                groups.move_to_end(key)
                suppressed = policy == "emit_summary" or state["count"] % every_n != 0
                state["suppressed_count"] += suppressed
                return suppressed

            if len(groups) >= _DUPLICATE_GROUP_LIMIT:
                _, oldest = groups.popitem(last=False)
                summary = self._finalize_duplicate_summary(oldest)
                if summary is not None:
                    evicted = (oldest, summary)
            groups[key] = {
                "fingerprint": event.get("fingerprint"),
                "_capture": capture_state(),
                "policy": policy,
                "count": 1,
                "suppressed_count": 0,
                "code": event.get("code"),
                "source": event.get("source"),
                "level": event.get("level"),
                "last_message": event.get("message"),
            }
        if evicted is not None:
            self._emit_duplicate_summary(*evicted)
        return False

    def _finalize_coalesced_warnings(
        self, groups: Iterable[Dict[str, Any]]
    ) -> list[_PendingSummary]:
        finalized = []
        for state in groups:
            if state["count"] > 0:
                summary = self._build_coalesced_warning_summary(state)
                self._coalesced_warning_summaries.append(summary)
                state["count"] = 0
                finalized.append((state, summary))
        return finalized

    def _expire_coalesced_warnings(self, now: float, window_s: float) -> list[_PendingSummary]:
        groups = self._warning_coalesce_state
        if not groups:
            return []
        oldest = next(iter(groups.values()))
        if window_s > 0 and now - oldest["last_timestamp"] <= window_s:
            return []
        newest = next(reversed(groups.values()))
        if window_s <= 0 or now - newest["last_timestamp"] > window_s:
            self._warning_coalesce_state = OrderedDict()
            self._warning_coalesce_peak = 0
            return self._finalize_coalesced_warnings(groups.values())

        expired = []
        while now - oldest["last_timestamp"] > window_s:
            _, state = groups.popitem(last=False)
            if state["count"] > 0:
                expired.append(state)
            oldest = next(iter(groups.values()))
        if 2 * len(groups) < self._warning_coalesce_peak:
            self._warning_coalesce_state = groups.copy()
            self._warning_coalesce_peak = len(groups)
        return self._finalize_coalesced_warnings(expired)

    def _emit_coalesced_warning_summaries(self, summaries: Iterable[_PendingSummary]) -> None:
        # Dispatch outside the coalescing lock because handlers may emit.
        for state, summary in summaries:
            self._emit_deferred_summary(
                state,
                "WARNING",
                INTERNAL_CODES[_COALESCED_WARNING_CODE]["message"],
                _COALESCED_WARNING_CODE,
                summary,
            )

    def flush_coalesced_warnings(self) -> List[Dict[str, Any]]:
        with self._warning_coalesce_lock:
            if not self._warning_coalesce_state:
                return []
            finalized = self._expire_coalesced_warnings(
                monotonic(), self._config.warning_coalesce_window_s
            )
            finalized.extend(
                self._finalize_coalesced_warnings(self._warning_coalesce_state.values())
            )
        self._emit_coalesced_warning_summaries(finalized)
        return [summary for _, summary in finalized]

    def _maybe_coalesce_warning(self, event: Dict[str, Any]) -> bool:
        window_s = self._config.warning_coalesce_window_s
        eligible = window_s > 0 and event["level"] == "WARNING"
        if not eligible and not self._warning_coalesce_state:
            return False
        if event.get("code") in _DEFERRED_SUMMARY_CODES:
            return False
        key = self._coalesce_warning_key(event) if eligible else None
        suppressed = False
        with self._warning_coalesce_lock:
            now = monotonic()
            finalized = self._expire_coalesced_warnings(now, window_s)
            if key is not None:
                extra = event.get("extra") or {}
                groups = self._warning_coalesce_state
                state = groups.get(key)
                if state is None:
                    state = {
                        "_capture": capture_state(),
                        "count": 0,
                        "source": event.get("source"),
                        "code": event.get("code"),
                        "resource": extra.get("resource"),
                        "caller": extra.get("caller"),
                    }
                    groups[key] = state
                    self._warning_coalesce_peak = max(self._warning_coalesce_peak, len(groups))
                else:
                    suppressed = True
                    state["count"] += 1
                    groups.move_to_end(key)
                state["last_timestamp"] = now
                state["message"] = event.get("message")
                for field in _COALESCED_WARNING_RETRY_FIELDS:
                    if field in extra:
                        state[field] = extra[field]
        if finalized:
            self._emit_coalesced_warning_summaries(finalized)
        return suppressed

    def emit(
        self,
        level: str,
        message: str,
        *,
        source: Optional[str] = None,
        extra: Optional[Dict[str, Any]] = None,
        category: Optional[str] = None,
        code: Optional[str] = None,
        tags: Optional[List[str]] = None,
        exception_type: Optional[str] = None,
        correlation_id: Optional[str] = None,
        metadata_only: bool = False,
        safe_extra: Optional[Dict[str, Any]] = None,
    ) -> Dict[str, Any]:
        if metadata_only or safe_extra is not None:
            from .capture import METADATA_ONLY

            with diagnostic_scope(
                METADATA_ONLY if metadata_only else DETAILED, safe_extra=safe_extra
            ):
                return self.emit(
                    level,
                    message,
                    source=source,
                    extra=extra,
                    category=category,
                    code=code,
                    tags=tags,
                    exception_type=exception_type,
                    correlation_id=correlation_id,
                )
        # A callback may emit another diagnostic while this event is being
        # constructed. Only the tracked manager call may acknowledge receipt.
        receipt = _EMISSION_RECEIPT.get()
        if receipt is not None:
            if receipt.claimed:
                receipt = None
            else:
                receipt.claimed = True
        policy = get_capture_policy()
        facts = capture_facts(safe_extra)
        # Copied, never aliased: the event's `extra` is enriched below with
        # `smonitor`, `title` and the resolved `hint`. Writing those into the
        # caller's own dict would leak one event's hint onto the next event
        # emitted with the same dict — including events with no code at all.
        extra_data = {**(dict(extra) if extra else {}), **facts} if policy.extra else facts
        if not policy.extra:
            # Drop unapproved metadata before fingerprinting/routing/observers.
            source = source[:256] if type(source) is str else None
            code = code if type(code) is str else None
            category = category[:256] if type(category) is str else None
            exception_type = exception_type[:128] if type(exception_type) is str else None
            correlation_id = correlation_id[:256] if type(correlation_id) is str else None
            tags = None
            if type(level) is not str or len(level) > 32:
                from .._diagnostics import CapturePolicyError

                raise CapturePolicyError()
        if not policy.exception_text:
            message = ""
        resolved_correlation_id = (
            correlation_id or extra_data.get("correlation_id") or self._default_correlation_id
        )
        if not self.enabled:
            if not policy.exception_text:
                message, hint, _ = self._resolve_message_and_hint(message, code, extra_data)
            else:
                hint = None
            return {
                "timestamp": datetime.now(timezone.utc).isoformat(),
                "level": level,
                "source": source,
                "message": message,
                "context": None,
                "extra": extra_data,
                "category": category,
                "code": code,
                "tags": tags,
                "exception_type": exception_type,
                "run_id": self._run_id,
                "session_id": self._session_id,
                "correlation_id": resolved_correlation_id,
                "fingerprint": build_event_fingerprint(
                    code=code,
                    source=source,
                    exception_type=exception_type,
                    extra=extra_data,
                ),
                "human_summary": build_human_summary(
                    level=str(level).upper(),
                    message=message,
                    code=code,
                    source=source,
                    hint=hint,
                    extra=extra_data,
                ),
            }

        if self._config.silence and _is_silenced_source(source, self._config.silence):
            return {}

        message, hint, code_meta = self._resolve_message_and_hint(message, code, extra_data)

        event = {
            "timestamp": datetime.now(timezone.utc).isoformat(),
            "level": str(level).upper(),
            "source": source,
            "message": message,
            "context": get_context(self._config.trace_depth),
            "extra": extra_data,
            "category": category,
            "code": code,
            "tags": tags,
            "exception_type": exception_type,
            "run_id": self._run_id,
            "session_id": self._session_id,
            "correlation_id": resolved_correlation_id,
            "fingerprint": build_event_fingerprint(
                code=code,
                source=source,
                exception_type=exception_type,
                extra=extra_data,
            ),
        }
        # mark as smonitor-emitted
        event["extra"].setdefault("smonitor", True)

        if code_meta:
            title = code_meta.get("title")
            if policy.extra or type(title) is str:
                event["extra"].setdefault("title", title)

        if hint:
            event["extra"].setdefault("hint", hint)
        event["human_summary"] = build_human_summary(
            level=event["level"],
            message=event["message"],
            code=event.get("code"),
            source=event.get("source"),
            hint=event["extra"].get("hint"),
            extra=event["extra"],
        )

        # Honor configured threshold before routing/printing.
        if _level_value(event["level"]) < _level_value(self._config.level):
            return event

        if receipt is not None:
            receipt.accepted = True

        if self._maybe_coalesce_warning(event):
            return event

        if self._maybe_apply_duplicate_policy(event):
            return event

        # Deferred summaries keep the original source for attribution.
        if self._config.profile in {"dev", "qa"} and source and code not in _DEFERRED_SUMMARY_CODES:
            contract = self._signals.get(source)
            if contract is None:
                # Backward-compatible fallback: match nearest source prefix.
                # Example: source "pkg.mod.func" can match SIGNALS["pkg.mod"].
                parts = source.split(".")
                for idx in range(len(parts) - 1, 0, -1):
                    prefix = ".".join(parts[:idx])
                    contract = self._signals.get(prefix)
                    if contract is not None:
                        break
            if contract:
                required = contract.get("extra_required", [])
                missing = [k for k in required if k not in event["extra"]]
                if missing:
                    msg = f"Missing extra fields: {', '.join(missing)}"
                    if self._config.strict_signals:
                        raise ValueError(msg)
                    event["extra"].setdefault("contract_warning", msg)
            elif code is None:
                msg = "Missing code for event (dev/qa profile)."
                if self._config.strict_signals:
                    raise ValueError(msg)
                event["extra"].setdefault("contract_warning", msg)

        # Event schema validation (dev/qa only)
        if self._config.profile in {"dev", "qa"}:
            errors = validate_event(event)
            if errors:
                if self._config.strict_schema:
                    raise ValueError("; ".join(errors))
                event["extra"].setdefault("schema_warning", "; ".join(errors))

        if event["level"] == "WARNING":
            self._counts["warnings_total"] += 1
        if event["level"] == "ERROR":
            self._counts["errors_total"] += 1

        routed_event, target_handlers = self._policy.apply(event, self._handlers)
        if _EVENT_OBSERVERS or target_handlers:
            once_code = None
            routed_code = routed_event.get("code")
            if (
                target_handlers
                and routed_event.get("level") == "WARNING"
                and isinstance(routed_code, str)
            ):
                routed_meta = (
                    code_meta
                    if routed_code == code
                    else self._codes.get(routed_code) or INTERNAL_CODES.get(routed_code)
                )
                if isinstance(routed_meta, dict) and routed_meta.get("user_console_once") is True:
                    once_code = routed_code
            self._dispatch_event(
                routed_event, target_handlers, capture_extra=policy.extra, once_code=once_code
            )
        self._record_event(routed_event)
        return event

    def _dispatch_event(
        self,
        event: Dict[str, Any],
        handlers: Iterable[Any],
        *,
        capture_extra: bool,
        once_code: str | None = None,
    ) -> None:
        active = getattr(_DISPATCH_LOCAL, "active", None)
        if active is None:
            active = _DISPATCH_LOCAL.active = set()
        for observer in tuple(_EVENT_OBSERVERS):
            identity = id(observer)
            if identity in active:
                continue
            active.add(identity)
            try:
                observer(event, profile=self._config.profile)
            except Exception:
                # A diagnostic observer must never change the library call.
                pass
            finally:
                active.remove(identity)
        for handler in handlers:
            identity = id(handler)
            if identity in active:
                continue
            profile = self._config.profile
            reserved_code = (
                once_code if profile == "user" and isinstance(handler, ConsoleHandler) else None
            )
            if reserved_code is not None:
                with self._user_warning_lock:
                    if reserved_code in self._shown_user_warning_codes:
                        continue
                    self._shown_user_warning_codes.add(reserved_code)
            active.add(identity)
            try:
                handler.handle(event, profile=profile)
            except BaseException as error:
                if reserved_code is not None:
                    with self._user_warning_lock:
                        self._shown_user_warning_codes.discard(reserved_code)
                if not isinstance(error, Exception):
                    raise
                # Handlers must not raise
                name = getattr(handler, "name", handler.__class__.__name__)
                if not capture_extra and type(name) is not str:
                    name = type(handler).__name__
                self._handler_errors[name] = self._handler_errors.get(name, 0) + 1
                threshold = self._config.handler_error_threshold
                count = self._handler_errors[name]
                if (
                    threshold > 0
                    and count >= threshold
                    and name not in self._degraded_handlers_announced
                ):
                    warning_msg = INTERNAL_CODES["SMONITOR-HANDLER-DEGRADED"]["message"].format(
                        name=name, count=count, threshold=threshold
                    )
                    self._runtime_warnings.append(warning_msg)
                    self._degraded_handlers_announced.add(name)
                    try:
                        warnings.warn(warning_msg, RuntimeWarning, stacklevel=3)
                    except Exception:
                        # The report retains the warning and failure count even
                        # when a warning filter raises during announcement.
                        pass
            finally:
                active.remove(identity)

    def _record_event(self, event: Dict[str, Any]) -> None:
        if not self._event_buffer.maxlen:
            return
        with self._event_buffer_lock:
            if not self._event_buffer.maxlen:
                return
            generation = self._event_buffer_generation

        # Copy outside the lock because event payloads can define copy hooks.
        retained = deepcopy(event)
        with self._event_buffer_lock:
            if generation == self._event_buffer_generation:
                self._event_buffer.append(retained)

    def _resize_event_buffer(self, size: int) -> None:
        size = min(max(0, size), maxsize)
        if size == self._event_buffer.maxlen:
            return
        if size == 0:
            # In-flight copies belong to the history being cleared.
            self._event_buffer_generation += 1
            self._event_buffer = deque(maxlen=0)
        else:
            self._event_buffer = deque(self._event_buffer, maxlen=size)

    def recent_events(self, limit: Optional[int] = None) -> List[Dict[str, Any]]:
        if limit is not None:
            if limit <= 0:
                return []
            limit = index(limit)
        with self._event_buffer_lock:
            if limit is None or limit >= len(self._event_buffer):
                return list(self._event_buffer)
            events = list(islice(reversed(self._event_buffer), limit))
        events.reverse()
        return events

    def _timeline_for_export(self) -> List[Dict[str, Any]]:
        with self._profiling_lock:
            timeline = list(self._timeline)
        return _serialize_timeline(timeline)

    def report(self) -> Dict[str, Any]:
        report, _ = self._report_and_events()
        return report

    def _report_and_events(self) -> tuple[Dict[str, Any], List[Dict[str, Any]]]:
        retained_events = self.recent_events()
        timings_summary = {}
        with self._profiling_lock:
            for key, series in self._timings.items():
                values_sorted = sorted(series.samples)
                n = len(values_sorted)
                p50 = values_sorted[int(0.5 * (n - 1))]
                p95 = values_sorted[int(0.95 * (n - 1))]
                timings_summary[key] = {
                    "count": series.count,
                    "sample_count": n,
                    "p50_ms": p50,
                    "p95_ms": p95,
                    "max_ms": series.max_ms,
                }
                if series.series_limited:
                    timings_summary[key]["series_limited"] = True
            timeline = list(self._timeline)
            profiling_omitted_records = self._profiling_omitted_records
        # Aggregate by module prefix
        timings_by_module: Dict[str, Dict[str, float]] = {}
        for key, summary in timings_summary.items():
            module = key.rsplit(".", 1)[0] if "." in key else key
            mod = timings_by_module.setdefault(
                module,
                {"count": 0, "sample_count": 0, "p50_ms": 0.0, "p95_ms": 0.0, "max_ms": 0.0},
            )
            mod["count"] += summary["count"]
            mod["sample_count"] += summary["sample_count"]
            mod["p50_ms"] = max(mod["p50_ms"], summary["p50_ms"])
            mod["p95_ms"] = max(mod["p95_ms"], summary["p95_ms"])
            mod["max_ms"] = max(mod["max_ms"], summary["max_ms"])

        timings_by_tag: Dict[str, Dict[str, float]] = {}
        durations_by_tag: Dict[str, List[float]] = {}
        for entry in timeline:
            if "duration_ms" not in entry:
                continue
            for tag in entry.get("tags", []) or []:
                durations_by_tag.setdefault(tag, []).append(entry["duration_ms"])

        for tag, values in durations_by_tag.items():
            values_sorted = sorted(values)
            n = len(values_sorted)
            timings_by_tag[tag] = {
                "count": n,
                "p50_ms": values_sorted[int(0.5 * (n - 1))],
                "p95_ms": values_sorted[int(0.95 * (n - 1))],
                "max_ms": max(values_sorted),
            }

        events_by_code: Dict[str, int] = {}
        events_by_category: Dict[str, int] = {}
        events_by_fingerprint: Dict[str, int] = {}
        #: The code behind each fingerprint, so a triage row can say whether it
        #: is an incident at all. A fingerprint is built from `code`, `source`,
        #: `exception_type` and a subset of `extra`; with no code, only `source`
        #: remains, and every uncoded event from one module collapses into one
        #: bucket whatever it says. Measured on a real suite: 219 of 289 events
        #: in one bucket carrying 102 distinct messages, presented as a single
        #: recurring incident (uibcdf/smonitor#11).
        code_by_fingerprint: Dict[str, Optional[str]] = {}
        events_by_source: Dict[str, int] = {}
        events_by_resource: Dict[str, int] = {}
        slow_signals_recent: List[Dict[str, Any]] = []
        for event in retained_events:
            code = event.get("code")
            if code:
                events_by_code[str(code)] = events_by_code.get(str(code), 0) + 1
            category = event.get("category")
            if category:
                events_by_category[str(category)] = events_by_category.get(str(category), 0) + 1
            fingerprint = event.get("fingerprint")
            if fingerprint:
                key = str(fingerprint)
                events_by_fingerprint[key] = events_by_fingerprint.get(key, 0) + 1
                if code_by_fingerprint.get(key) is None:
                    code_by_fingerprint[key] = str(code) if code else None
            source = event.get("source")
            if source:
                key = str(source)
                events_by_source[key] = events_by_source.get(key, 0) + 1
            extra = event.get("extra") or {}
            resource = extra.get("resource") if isinstance(extra, dict) else None
            if resource:
                key = str(resource)
                events_by_resource[key] = events_by_resource.get(key, 0) + 1
            if code == "SMONITOR-SIGNAL-SLOW":
                extra = event.get("extra") or {}
                slow_signals_recent.append(
                    {
                        "timestamp": event.get("timestamp"),
                        "source": event.get("source"),
                        "duration_ms": extra.get("duration_ms"),
                        "threshold_ms": extra.get("threshold_ms"),
                        "signal_tags": extra.get("signal_tags") or event.get("tags"),
                    }
                )
        slow_signals_recent = slow_signals_recent[-10:]
        with self._warning_coalesce_lock:
            coalesced_warnings = self._coalesced_warning_summaries.copy()
            coalesced_warnings.extend(
                self._build_coalesced_warning_summary(state)
                for state in self._warning_coalesce_state.values()
                if state["count"] > 0
            )
        with self._duplicate_lock:
            duplicate_summaries = self._duplicate_summaries.copy()
            duplicate_summaries.extend(
                self._build_duplicate_summary(state)
                for state in self._duplicate_state.values()
                if state["suppressed_count"] > 0
            )
        top_codes = _top_items(events_by_code)
        top_sources = _top_items(events_by_source)
        top_fingerprints = [
            {**item, "code": code_by_fingerprint.get(item["key"])}
            for item in _top_items(events_by_fingerprint)
        ]
        most_noisy_resources = _top_items(events_by_resource)
        top_redundant_conversions = _top_items(self._redundant_conversions_by_callsite)
        expensive_entries = sorted(
            ({"key": key, **summary} for key, summary in timings_summary.items()),
            key=lambda item: (-item["p95_ms"], item["key"]),
        )[:5]
        expensive_tags = sorted(
            ({"key": key, **summary} for key, summary in timings_by_tag.items()),
            key=lambda item: (-item["p95_ms"], item["key"]),
        )[:5]
        blocking_incidents = [
            event
            for event in retained_events
            if _level_value(str(event.get("level"))) >= _level_value("ERROR")
        ][-10:]
        actionable_incidents = [
            event
            for event in retained_events
            if isinstance((event.get("extra") or {}), dict)
            and (event.get("extra") or {}).get("recommended_action")
        ][-10:]
        # An uncoded event is a log line the bridge captured, not an incident, and
        # a list named `recurrent_incidents` should not be where it is reported.
        # `top_fingerprints` still carries every bucket, now labelled with its
        # code, so nothing is hidden -- it is only kept out of the list whose
        # name asserts what it is.
        recurrent_incidents = [
            item for item in top_fingerprints if item["count"] > 1 and item["code"]
        ]

        profiling_meta = {}
        hooks = self._config.profiling_hooks or []
        for hook in hooks:
            if not get_capture_policy().extra:
                break
            try:
                data = hook()
                if isinstance(data, dict):
                    profiling_meta.update(data)
            except Exception:
                continue
        report = {
            **self._counts,
            "run_id": self._run_id,
            "session_id": self._session_id,
            "handler_errors": dict(self._handler_errors),
            "handler_errors_total": sum(self._handler_errors.values()),
            "degraded_handlers": [
                name for name, count in self._handler_errors.items() if count > 0
            ],
            "timings": timings_summary,
            **(
                {"profiling_omitted_records": profiling_omitted_records}
                if profiling_omitted_records
                else {}
            ),
            "timings_by_module": timings_by_module,
            "timings_by_tag": timings_by_tag,
            "timeline": _serialize_timeline(timeline),
            "profiling_meta": profiling_meta,
            "peak_memory": None,
            "events_buffered": len(retained_events),
            "runtime_warnings": list(self._runtime_warnings),
            "events_by_code": events_by_code,
            "events_by_category": events_by_category,
            "events_by_fingerprint": events_by_fingerprint,
            "events_by_source": events_by_source,
            "events_by_resource": events_by_resource,
            "slow_signals_recent": slow_signals_recent,
            "coalesced_warnings": list(coalesced_warnings),
            "duplicate_summaries": list(duplicate_summaries),
            "redundant_conversions_total": sum(self._redundant_conversions_by_callsite.values()),
            "redundant_conversions_by_callsite": dict(self._redundant_conversions_by_callsite),
            "redundant_conversions_recent": list(self._redundant_conversions_recent),
            "top_redundant_conversions": top_redundant_conversions,
            "top_codes": top_codes,
            "top_sources": top_sources,
            "top_fingerprints": top_fingerprints,
            "most_noisy_resources": most_noisy_resources,
            "most_expensive_entries": expensive_entries,
            "most_expensive_tags": expensive_tags,
            "blocking_incidents": blocking_incidents,
            "actionable_incidents": actionable_incidents,
            "recurrent_incidents": recurrent_incidents,
        }
        return report, retained_events

    def get_codes(self) -> Dict[str, Dict[str, Any]]:
        return dict(self._codes)

    def get_providers(self) -> Dict[str, Dict[str, Any]]:
        """Return detached provider declarations and unapplied recommendations."""
        with self._catalog_lock:
            return deepcopy(self._providers)

    def get_signals(self) -> Dict[str, Dict[str, Any]]:
        return dict(self._signals)

    def get_runtime_identifiers(self) -> Dict[str, Optional[str]]:
        return {
            "run_id": self._run_id,
            "session_id": self._session_id,
            "correlation_id": self._default_correlation_id,
        }


#: Every keyword `Manager.configure` accepts, derived from the signature that
#: defines them rather than restated beside it.
#:
#: Three lists of configuration keys had drifted apart: this signature, the
#: `SMONITOR` allowlist in `smonitor.config`, and what `smonitor.configure()`
#: forwards here. `silence` and `duplicate_policy` were accepted here and
#: rejected by the validator — `silence` in the canonical guide's own first
#: example — while `style` sat in the shipped template and was accepted by
#: nobody, raising `TypeError` inside the host library's import. Deriving the
#: set is what keeps those three in agreement.
CONFIGURE_PARAMETERS: frozenset[str] = frozenset(
    inspect.signature(Manager.configure).parameters
) - {"self"}


_manager_singleton: Optional[Manager] = None
_MANAGER_LOCK = threading.RLock()


def get_manager() -> Manager:
    global _manager_singleton
    if _manager_singleton is None:
        with _MANAGER_LOCK:
            if _manager_singleton is None:
                _manager_singleton = Manager()
    return _manager_singleton
