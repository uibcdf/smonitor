"""Read saved bundles and apply their event redactions."""

from __future__ import annotations

import json
from dataclasses import dataclass
from pathlib import Path

from ._diagnostics import BundleRenderError
from .bundle import (
    _SENTINEL_RECEIPT_SCHEMA,
    _SENTINEL_SNAPSHOT_SCHEMA,
    _SENTINEL_SNAPSHOT_SCHEMA_PREFIX,
    _load_bundle,
    _sanitize_event,
)


@dataclass(frozen=True)
class _Redactions:
    fields: tuple[str, ...]
    drop_extra: bool
    drop_context: bool

    @classmethod
    def from_bundle(cls, bundle):
        policy = _mapping(bundle.get("redactions"))
        fields = policy.get("redact_fields")
        return cls(
            tuple(path for path in fields if isinstance(path, str))
            if isinstance(fields, list)
            else (),
            policy.get("drop_extra") is True,
            policy.get("drop_context") is True,
        )

    def combine(self, other):
        return _Redactions(
            tuple(dict.fromkeys((*self.fields, *other.fields))),
            self.drop_extra or other.drop_extra,
            self.drop_context or other.drop_context,
        )

    def sanitize_event(self, event):
        return _sanitize_event(
            event,
            drop_extra=self.drop_extra,
            drop_context=self.drop_context,
            redact_fields=self.fields,
        )


def _mapping(value):
    return value if isinstance(value, dict) else {}


def _count(value):
    return value if type(value) is int and value >= 0 else None


def _unique_object(pairs):
    result = {}
    for key, value in pairs:
        if key in result:
            raise ValueError
        result[key] = value
    return result


def _summary_rows(value):
    if isinstance(value, list):
        yield from (row for row in value if isinstance(row, dict))


def _bundle_summary(bundle):
    return {**bundle["report"], **_mapping(bundle.get("triage"))}


def _incident_samples(summary):
    for key in ("blocking_incidents", "actionable_incidents"):
        yield from _summary_rows(summary.get(key))


def _load_inputs(bundle_path, events_path, *, include_event_file=False, require_receipt=False):
    try:
        bundle = _load_bundle(bundle_path)
    except (OSError, ValueError, RecursionError) as error:
        raise BundleRenderError("SMONITOR-BUNDLE-RENDER-INVALID") from error

    if bundle.get("schema") == _SENTINEL_RECEIPT_SCHEMA:
        from ._sentinel_receive import _receipt_snapshot

        try:
            bundle = _receipt_snapshot(bundle)
        except ValueError as error:
            raise BundleRenderError("SMONITOR-BUNDLE-RENDER-INVALID") from error
    elif require_receipt:
        raise BundleRenderError("SMONITOR-BUNDLE-RENDER-INVALID")
    events = bundle.get("events", [])
    schema = bundle.get("schema")
    if isinstance(schema, str) and schema.startswith(_SENTINEL_SNAPSHOT_SCHEMA_PREFIX):
        if schema != _SENTINEL_SNAPSHOT_SCHEMA or events or events_path is not None:
            raise BundleRenderError("SMONITOR-BUNDLE-RENDER-INVALID")
        include_event_file = False
    if (
        not isinstance(bundle.get("report"), dict)
        or not isinstance(events, list)
        or (events_path is not None and events)
    ):
        raise BundleRenderError("SMONITOR-BUNDLE-RENDER-INVALID")
    try:
        if include_event_file and not events and events_path is None:
            sibling = Path(bundle_path).with_name("events.jsonl")
            if sibling.is_file():
                events_path = sibling
        if events_path is not None:
            with Path(events_path).open(encoding="utf-8") as stream:
                events = [json.loads(line) for line in stream if line.strip()]
    except (OSError, ValueError, RecursionError) as error:
        raise BundleRenderError("SMONITOR-BUNDLE-RENDER-INVALID") from error
    if any(not isinstance(event, dict) for event in events):
        raise BundleRenderError("SMONITOR-BUNDLE-RENDER-INVALID")
    return bundle, events
