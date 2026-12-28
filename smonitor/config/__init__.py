from __future__ import annotations

import os
from pathlib import Path
from typing import Any, Dict, Optional

from .._diagnostics import CODES as INTERNAL_CODES
from ..core.capture import safe_metadata_template
from ..core.manager import CONFIGURE_PARAMETERS
from ..handlers._validation import handler_error
from ..policy.engine import _parse_rate_limit
from .discovery import discover_config

#: Keywords `Manager.configure` accepts that are *not* keys of the `SMONITOR`
#: block. Catalogs and policy are separate top-level names in `_smonitor.py`;
#: the rest are supplied at runtime and have no place in a config file.
_NOT_CONFIG_BLOCK_KEYS = frozenset(
    {
        "codes",
        "signals",
        "routes",
        "filters",
        "config_path",
        "run_id",
        "session_id",
        "correlation_id",
    }
)

#: The `SMONITOR` block is the manager's configuration surface minus what is set
#: elsewhere, plus `strict_config`, which governs this validation rather than the
#: manager. Derived, so a keyword added to `Manager.configure` cannot become a
#: key this validator rejects.
ALLOWED_SMONITOR_KEYS = (CONFIGURE_PARAMETERS - _NOT_CONFIG_BLOCK_KEYS) | {"strict_config"}


def load_project_config(start: Optional[Path] = None) -> Optional[Dict[str, Any]]:
    base = start or Path.cwd()
    return discover_config(base)


def build_effective_config(
    project_cfg: Optional[Dict[str, Any]],
    overrides: Dict[str, Any],
) -> Dict[str, Any]:
    if not project_cfg:
        return dict(overrides)

    smonitor_cfg = project_cfg.get("SMONITOR")
    if not isinstance(smonitor_cfg, dict):
        smonitor_cfg = {}
    profiles = project_cfg.get("PROFILES")
    profile_name = (
        overrides.get("profile") or project_cfg.get("PROFILE") or smonitor_cfg.get("profile")
    )

    effective = {}
    selected = (
        profiles.get(profile_name)
        if isinstance(profiles, dict) and isinstance(profile_name, str)
        else None
    )
    for block in (smonitor_cfg, selected):
        if not isinstance(block, dict):
            continue
        # A malformed file must not detach working application handlers on
        # import. Strict validation below still diagnoses the original entry.
        for key, value in block.items():
            if key == "handlers" and (not isinstance(value, list) or handler_error(value)):
                continue
            effective[key] = value
    if isinstance(profile_name, str) and profile_name:
        effective["profile"] = profile_name

    # Apply overrides (highest priority)
    effective.update({k: v for k, v in overrides.items() if v is not None})
    return effective


def load_env_config() -> Dict[str, Any]:
    def _get_bool(key: str) -> Optional[bool]:
        val = os.getenv(key)
        if val is None:
            return None
        return val.strip().lower() in {"1", "true", "yes", "on"}

    def _get_int(key: str) -> Optional[int]:
        val = os.getenv(key)
        if val is None:
            return None
        try:
            return int(val)
        except ValueError:
            return None

    def _get_float(key: str) -> Optional[float]:
        val = os.getenv(key)
        if val is None:
            return None
        try:
            return float(val)
        except ValueError:
            return None

    def _get_unit_float(key: str) -> Optional[float]:
        out = _get_float(key)
        if out is None:
            return None
        # Keep sample rates within [0.0, 1.0]. Invalid values are ignored.
        if out < 0.0 or out > 1.0:
            return None
        return out

    max_series = _get_int("SMONITOR_PROFILING_MAX_SERIES")
    return {
        "profile": os.getenv("SMONITOR_PROFILE"),
        "level": os.getenv("SMONITOR_LEVEL"),
        "trace_depth": _get_int("SMONITOR_TRACE_DEPTH"),
        "capture_warnings": _get_bool("SMONITOR_CAPTURE_WARNINGS"),
        "capture_logging": _get_bool("SMONITOR_CAPTURE_LOGGING"),
        "capture_exceptions": _get_bool("SMONITOR_CAPTURE_EXCEPTIONS"),
        "show_traceback": _get_bool("SMONITOR_SHOW_TRACEBACK"),
        "args_summary": _get_bool("SMONITOR_ARGS_SUMMARY"),
        "profiling": _get_bool("SMONITOR_PROFILING"),
        "strict_signals": _get_bool("SMONITOR_STRICT_SIGNALS"),
        "strict_schema": _get_bool("SMONITOR_STRICT_SCHEMA"),
        "strict_config": _get_bool("SMONITOR_STRICT_CONFIG"),
        "enabled": _get_bool("SMONITOR_ENABLED"),
        "profiling_buffer_size": _get_int("SMONITOR_PROFILING_BUFFER"),
        "profiling_max_series": max_series if max_series is not None and max_series >= 0 else None,
        "profiling_sample_rate": _get_unit_float("SMONITOR_PROFILING_SAMPLE"),
        "event_buffer_size": _get_int("SMONITOR_EVENT_BUFFER"),
        "handler_error_threshold": _get_int("SMONITOR_HANDLER_ERROR_THRESHOLD"),
        "slow_signal_ms": _get_float("SMONITOR_SLOW_SIGNAL_MS"),
        "slow_signal_level": os.getenv("SMONITOR_SLOW_SIGNAL_LEVEL"),
        "warning_coalesce_window_s": _get_float("SMONITOR_WARNING_COALESCE_WINDOW_S"),
    }


def extract_policy(project_cfg: Optional[Dict[str, Any]]) -> Dict[str, Any]:
    if not project_cfg:
        return {}
    return {
        "routes": project_cfg.get("ROUTES"),
        "filters": project_cfg.get("FILTERS"),
    }


def extract_codes(project_cfg: Optional[Dict[str, Any]]) -> Dict[str, Any]:
    if not project_cfg:
        return {}
    return project_cfg.get("CODES") or {}


def extract_signals(project_cfg: Optional[Dict[str, Any]]) -> Dict[str, Any]:
    if not project_cfg:
        return {}
    return project_cfg.get("SIGNALS") or {}


def validate_config(project_cfg: Optional[Dict[str, Any]]) -> list[str]:
    if not project_cfg:
        return []
    errors: list[str] = []
    allowed_top = {"PROFILE", "SMONITOR", "PROFILES", "ROUTES", "FILTERS", "CODES", "SIGNALS"}
    for key in project_cfg.keys():
        if key not in allowed_top:
            errors.append(f"Unknown top-level key: {key}")

    if "SMONITOR" in project_cfg and not isinstance(project_cfg["SMONITOR"], dict):
        errors.append("SMONITOR must be a dict")
    if "PROFILES" in project_cfg and not isinstance(project_cfg["PROFILES"], dict):
        errors.append("PROFILES must be a dict")
    if "ROUTES" in project_cfg and not isinstance(project_cfg["ROUTES"], list):
        errors.append("ROUTES must be a list")
    if "FILTERS" in project_cfg:
        filters = project_cfg["FILTERS"]
        if not isinstance(filters, list):
            errors.append("FILTERS must be a list")
        else:
            for index, rule in enumerate(filters):
                rate = rule.get("rate_limit") if isinstance(rule, dict) else None
                if rate not in (None, "") and _parse_rate_limit(rate) is None:
                    entry = INTERNAL_CODES["SMONITOR-CONFIG-RATE-INVALID"]
                    errors.append(entry["message"].format(index=index))
    if "CODES" in project_cfg and not isinstance(project_cfg["CODES"], dict):
        errors.append("CODES must be a dict")
    if "SIGNALS" in project_cfg and not isinstance(project_cfg["SIGNALS"], dict):
        errors.append("SIGNALS must be a dict")

    def _validate_block(prefix: str, cfg: Dict[str, Any]) -> None:
        for key in cfg:
            if key not in ALLOWED_SMONITOR_KEYS:
                errors.append(f"Unknown {prefix} key: {key}")
        if "profiling_max_series" in cfg:
            value = cfg["profiling_max_series"]
            if type(value) is not int or value < 0:
                entry = INTERNAL_CODES["SMONITOR-CONFIG-PROFILING-SERIES-INVALID"]
                errors.append(f"{prefix}: {entry['message']}")
        bool_keys = {
            "capture_warnings",
            "capture_logging",
            "capture_exceptions",
            "show_traceback",
            "args_summary",
            "profiling",
            "strict_signals",
            "strict_schema",
            "strict_config",
            "enabled",
        }
        int_keys = {
            "trace_depth",
            "profiling_buffer_size",
            "event_buffer_size",
            "handler_error_threshold",
            "duplicate_every_n",
        }
        float_keys = {"profiling_sample_rate", "slow_signal_ms", "warning_coalesce_window_s"}
        str_keys = {"level", "theme", "profile", "slow_signal_level", "duplicate_policy"}
        list_keys = {"handlers", "silence", "profiling_hooks"}
        for key in bool_keys:
            if key in cfg and not isinstance(cfg[key], bool):
                errors.append(f"{prefix}.{key} must be a bool")
        for key in int_keys:
            if key in cfg and not isinstance(cfg[key], int):
                errors.append(f"{prefix}.{key} must be an int")
        for key in float_keys:
            if key in cfg and not isinstance(cfg[key], (float, int)):
                errors.append(f"{prefix}.{key} must be a float")
        for key in str_keys:
            if key in cfg and not isinstance(cfg[key], str):
                errors.append(f"{prefix}.{key} must be a string")
        for key in list_keys:
            if key in cfg and not isinstance(cfg[key], list):
                errors.append(f"{prefix}.{key} must be a list")
        if isinstance(cfg.get("handlers"), list) and (error := handler_error(cfg["handlers"])):
            errors.append(f"{prefix}.{error}")

    smonitor_cfg = project_cfg.get("SMONITOR") or {}
    if isinstance(smonitor_cfg, dict):
        _validate_block("SMONITOR", smonitor_cfg)

    profiles = project_cfg.get("PROFILES") or {}
    if isinstance(profiles, dict):
        for name, profile_cfg in profiles.items():
            if not isinstance(profile_cfg, dict):
                errors.append(f"PROFILE {name} must be a dict")
                continue
            _validate_block(f"PROFILES.{name}", profile_cfg)
    return errors


def validate_codes_signals(
    codes: Optional[Dict[str, Any]],
    signals: Optional[Dict[str, Any]],
) -> list[str]:
    errors: list[str] = []

    if codes is not None:
        if not isinstance(codes, dict):
            errors.append("CODES must be a dict")
        else:
            for code, entry in codes.items():
                if not isinstance(code, str):
                    errors.append(f"CODES key must be a string: {code}")
                    continue
                if not isinstance(entry, dict):
                    errors.append(f"CODES[{code}] must be a dict")
                    continue
                title = entry.get("title")
                if title is not None and not isinstance(title, str):
                    errors.append(f"CODES[{code}].title must be a string")
                message_fields = [
                    "message",
                    "user_message",
                    "dev_message",
                    "qa_message",
                    "agent_message",
                ]
                if not any(field in entry for field in message_fields):
                    errors.append(f"CODES[{code}] must define a message field")
                for field in message_fields + [
                    "user_hint",
                    "dev_hint",
                    "qa_hint",
                    "agent_hint",
                    "metadata_message",
                    "metadata_hint",
                ]:
                    if field in entry and not isinstance(entry[field], str):
                        errors.append(f"CODES[{code}].{field} must be a string")
                if "user_console_once" in entry and type(entry["user_console_once"]) is not bool:
                    diagnostic = INTERNAL_CODES["SMONITOR-CONFIG-USER-CONSOLE-ONCE-INVALID"]
                    errors.append(diagnostic["message"].format(code=code))
                for field in ("metadata_messages", "metadata_hints"):
                    if field not in entry:
                        continue
                    templates = entry[field]
                    if type(templates) is not dict:
                        errors.append(f"CODES[{code}].{field} must be a dict")
                        continue
                    for audience, template in templates.items():
                        if type(audience) is not str or audience not in {
                            "user",
                            "dev",
                            "qa",
                            "agent",
                        }:
                            errors.append(f"CODES[{code}].{field} has unsupported audience")
                        elif not safe_metadata_template(template):
                            errors.append(
                                f"CODES[{code}].{field}.{audience} must be a safe metadata template"
                            )

    if signals is not None:
        if not isinstance(signals, dict):
            errors.append("SIGNALS must be a dict")
        else:
            for name, entry in signals.items():
                if not isinstance(name, str):
                    errors.append(f"SIGNALS key must be a string: {name}")
                    continue
                if not isinstance(entry, dict):
                    errors.append(f"SIGNALS[{name}] must be a dict")
                    continue
                if "extra_required" in entry:
                    extra_required = entry["extra_required"]
                    if not isinstance(extra_required, list) or any(
                        not isinstance(item, str) for item in extra_required
                    ):
                        errors.append(f"SIGNALS[{name}].extra_required must be a list of strings")
                for field in ("warnings", "errors"):
                    if field in entry:
                        val = entry[field]
                        if not isinstance(val, list) or any(
                            not isinstance(item, str) for item in val
                        ):
                            errors.append(f"SIGNALS[{name}].{field} must be a list of strings")

    return errors


def validate_project_config(project_cfg: Optional[Dict[str, Any]]) -> list[str]:
    if not project_cfg:
        return []
    errors = validate_config(project_cfg)
    errors.extend(validate_codes_signals(project_cfg.get("CODES"), project_cfg.get("SIGNALS")))
    return errors
