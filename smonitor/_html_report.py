"""Render rich support bundles as standalone HTML."""

from __future__ import annotations

import json
from collections import Counter
from dataclasses import dataclass, field
from datetime import datetime, timezone
from functools import partial
from html import escape
from itertools import chain
from pathlib import Path

from ._diagnostics import BundleRenderError
from .bundle import (
    _SENTINEL_RECEIPT_SCHEMA,
    _SENTINEL_SNAPSHOT_SCHEMA,
    _SENTINEL_SNAPSHOT_SCHEMA_PREFIX,
    _load_bundle,
    _sanitize_event,
)

_STYLE = """
  * { box-sizing: border-box; }
  body { margin: 0; background: #f4f6fa; color: #1c283a;
         font: 1rem/1.5 system-ui, sans-serif; }
  main { max-width: 78rem; margin: auto; padding: clamp(1rem, 4vw, 3rem); }
  h1 { margin: 0; font-size: clamp(1.9rem, 5vw, 3rem); line-height: 1.15; }
  h2 { font-size: 1.3rem; margin: 0 0 .75rem; }
  header { background: #172d48; color: white; padding: clamp(1.25rem, 4vw, 2.5rem);
           border-radius: .8rem; }
  header p { margin: .65rem 0 0; color: #d7e3f5; overflow-wrap: anywhere; }
  section { margin-top: 2rem; }
  .metrics { display: grid; gap: .75rem; margin: 1rem 0 0;
             grid-template-columns: repeat(auto-fit, minmax(min(100%, 10rem), 1fr)); }
  .metrics div, .table, .empty { background: white; border: 1px solid #c9d5e5;
                                 border-radius: .75rem; }
  .metrics div, .empty { padding: .85rem 1rem; }
  dt { color: #405574; }
  dd { margin: 0; font-size: 1.8rem; font-weight: 650; font-variant-numeric: tabular-nums;
       overflow-wrap: anywhere; }
  .table { overflow: auto; }
  .table:focus-visible { outline: 2px solid #2359a3; outline-offset: 2px; }
  table { border-collapse: collapse; width: 100%; min-width: 40rem; text-align: left; }
  .table[aria-labelledby$="shared-codes"] table { min-width: 0; }
  th, td { padding: .65rem .9rem; vertical-align: top; overflow-wrap: anywhere; }
  th { background: #e9eff8; color: #233c5b; text-wrap: balance; }
  td { border-top: 1px solid #dce5f0; white-space: pre-line; }
  tbody tr:nth-child(even) { background: #f7f9fc; }
  .identity { font: .875rem/1.5 ui-monospace, monospace; }
  .empty { margin: 0; color: #405574; }
"""


@dataclass
class _Incident:
    code: str
    source: str | None = None
    hints: set[str] = field(default_factory=set)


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


@dataclass
class _RunView:
    report: dict
    fingerprints: dict | None
    code_counts: dict[str, int] | None
    exported_at: str | None
    incidents: list
    events: list[dict]
    shared: bool
    provenance: tuple[tuple[str, str], ...]


def _mapping(value):
    return value if isinstance(value, dict) else {}


def _summary_rows(value):
    if isinstance(value, list):
        yield from (row for row in value if isinstance(row, dict))


def _text(value):
    return value if isinstance(value, str) and value else None


def _count(value):
    return value if type(value) is int and value >= 0 else None


def _html(value):
    if _text(value) is not None:
        return escape(value)
    if _count(value) is not None:
        return str(value)
    return "&mdash;"


def _hint(event):
    extra = event.get("extra")
    summary = event.get("human_summary")
    if extra == "***":
        return None
    fallback = _mapping(extra).get("hint")
    if summary == "***" or fallback == "***":
        return "***"
    return _mapping(summary).get("hint", fallback)


def _event_order(event):
    return _timestamp_order(event.get("timestamp"))


def _timestamp_order(value):
    timestamp = _text(value)
    if timestamp is None:
        return (True, None)
    try:
        instant = datetime.fromisoformat(timestamp)
    except ValueError:
        return (True, None)
    return (False, instant if instant.tzinfo else instant.replace(tzinfo=timezone.utc))


def _incident_rows(summary, events, samples, redact_fields):
    if "fingerprint" in redact_fields:
        # Redacted fingerprints cannot identify distinct incident groups.
        return []

    counts = dict(_mapping(summary.get("events_by_fingerprint")))
    exported = Counter(
        event["fingerprint"]
        for event in events
        if _text(event.get("code")) and _text(event.get("fingerprint"))
    )
    incidents: dict[str, _Incident] = {}
    for event in chain(events, samples):
        code = _text(event.get("code"))
        fingerprint = _text(event.get("fingerprint"))
        if not code or not fingerprint or fingerprint == "***":
            continue
        incident = incidents.setdefault(fingerprint, _Incident(code))
        source = _text(event.get("source"))
        if code == "***":
            incident.code = code
        if incident.source is None or source == "***":
            incident.source = source
        hint = _text(_hint(event))
        if hint:
            incident.hints.add(hint)

    for key in ("top_fingerprints", "recurrent_incidents"):
        for row in _summary_rows(summary.get(key)):
            fingerprint = _text(row.get("key"))
            code = _text(row.get("code"))
            if not fingerprint or fingerprint == "***" or not code:
                continue
            # Aggregate labels were computed before event redaction.
            if "code" in redact_fields:
                code = "***"
            incidents.setdefault(fingerprint, _Incident(code))
            counts.setdefault(fingerprint, row.get("count"))

    ordered = sorted(incidents, key=lambda fp: (-(_count(counts.get(fp)) or exported[fp]), fp))
    return [
        (
            incidents[fp].code,
            incidents[fp].source,
            fp,
            _count(counts.get(fp)),
            exported[fp],
            "***" if "***" in incidents[fp].hints else "\n".join(sorted(incidents[fp].hints)),
        )
        for fp in ordered
    ]


def _table(headings, rows, *, section, empty):
    if not rows:
        return f'<p class="empty">{escape(empty)}</p>'

    header = "".join(f'<th scope="col">{escape(heading)}</th>' for heading in headings)
    body = []
    for row in rows:
        cells = []
        for heading, value in zip(headings, row, strict=True):
            cell = _html(value)
            if heading in {"Code", "Source", "Fingerprint"} and value:
                cell = f'<code class="identity">{cell}</code>'
            cells.append(f"<td>{cell}</td>")
        body.append("<tr>" + "".join(cells) + "</tr>")
    return (
        f'<div class="table" role="region" aria-labelledby="{section}" tabindex="0">'
        f"<table><thead><tr>{header}</tr></thead><tbody>{''.join(body)}</tbody></table></div>"
    )


def _retained_codes(summary, redact_fields, *, include_zero=False):
    counts = summary.get("events_by_code")
    if "code" in redact_fields or not isinstance(counts, dict):
        return None
    if any(_count(value) is None for value in counts.values()):
        return None
    return {
        code: count
        for code, count in counts.items()
        if code and code != "***" and (include_zero or count)
    }


def _shared_provenance(bundle):
    version = _text(bundle.get("smonitor_version"))
    if version and bundle.get("development") is True:
        version += " (development)"
    python = _mapping(bundle.get("python"))
    python_label = " ".join(
        filter(None, map(_text, (python.get("implementation"), python.get("version"))))
    )
    platform = _mapping(bundle.get("platform"))
    platform_label = " ".join(
        filter(None, map(_text, (platform.get("system"), platform.get("machine"))))
    )
    return tuple(
        (label, value)
        for label, value in (
            ("Recorded SMonitor version", version),
            ("Python", python_label),
            ("Platform", platform_label),
        )
        if value
    )


def _run_view(bundle, events, redactions):
    report = bundle["report"]
    summary = {**report, **_mapping(bundle.get("triage"))}
    sanitize = partial(
        _sanitize_event,
        drop_extra=redactions.drop_extra,
        drop_context=redactions.drop_context,
        redact_fields=redactions.fields,
    )
    events = sorted((sanitize(event) for event in events), key=_event_order)
    samples = (
        sanitize(row)
        for key in ("blocking_incidents", "actionable_incidents")
        for row in _summary_rows(summary.get(key))
    )
    fingerprints = summary.get("events_by_fingerprint")
    shared = bundle.get("schema") == _SENTINEL_SNAPSHOT_SCHEMA
    return _RunView(
        report=report,
        fingerprints=fingerprints if isinstance(fingerprints, dict) else None,
        code_counts=_retained_codes(summary, redactions.fields, include_zero=shared),
        exported_at=_text(bundle.get("generated_at")),
        incidents=_incident_rows(summary, events, samples, redactions.fields),
        events=events,
        shared=shared,
        provenance=_shared_provenance(bundle) if shared else (),
    )


def _cards(metrics):
    content = "".join(
        f"<div><dt>{escape(label)}</dt><dd>{_html(value)}</dd></div>" for label, value in metrics
    )
    return f'<dl class="metrics">{content}</dl>'


def _run_sections(run, prefix=""):
    metrics = (
        ("Warnings", _count(run.report.get("warnings_total"))),
        ("Errors", _count(run.report.get("errors_total"))),
        ("Retained events", _count(run.report.get("events_buffered"))),
    )
    heading = "h3" if prefix else "h2"
    if run.shared:
        codes_id = prefix + "shared-codes"
        table = _table(
            ("Code", "Retained"),
            sorted((run.code_counts or {}).items()),
            section=codes_id,
            empty="No diagnostic counts were selected for this snapshot.",
        )
        return f"""{_cards(metrics + run.provenance)}
<section><{heading} id="{codes_id}">Shared diagnostic counts</{heading}>
<p>Counts cover the selected codes in the retained events.</p>{table}</section>"""

    metrics += (("Exported rows", len(run.events)),)
    incidents_id = prefix + "incidents"
    timeline_id = prefix + "timeline"
    incidents = _table(
        ("Code", "Source", "Fingerprint", "Retained", "Exported", "Hints"),
        run.incidents,
        section=incidents_id,
        empty="No grouped incidents available.",
    )
    event_fields = ("timestamp", "level", "code", "source", "fingerprint", "message")
    timeline = _table(
        ("Time", "Level", "Code", "Source", "Fingerprint", "Message", "Hint"),
        [(*map(event.get, event_fields), _hint(event)) for event in run.events],
        section=timeline_id,
        empty="No exported event rows available.",
    )
    return f"""{_cards(metrics)}
<section><{heading} id="{incidents_id}">Grouped incidents</{heading}>{incidents}</section>
<section><{heading} id="{timeline_id}">Exported events</{heading}>{timeline}</section>"""


def _page(title, subtitle, content, *, style="", script="", local_refresh=False):
    policy = "default-src 'none'; style-src 'unsafe-inline'"
    if script:
        from base64 import b64encode
        from hashlib import sha256

        digest = b64encode(sha256(script.encode("utf-8")).digest()).decode("ascii")
        policy += f"; script-src 'sha256-{digest}'"
    if local_refresh:
        policy += "; connect-src 'self'"
    note = f"<p>{escape(subtitle)}</p>" if subtitle else ""
    script_tag = f"<script>{script}</script>" if script else ""
    return f"""<!doctype html>
<html lang="en">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<meta http-equiv="Content-Security-Policy" content="{policy}">
<title>{escape(title)}</title>
<style>{_STYLE}{style}</style>
</head>
<body>
<main>
<header><h1>{escape(title)}</h1>{note}</header>
{content}
</main>
{script_tag}
</body>
</html>
"""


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


def render_bundle(
    bundle_path: str | Path, output_path: str | Path, *, events_path: str | Path | None = None
) -> Path:
    """Write a new HTML report from one rich bundle and its optional event rows."""
    bundle, events = _load_inputs(bundle_path, events_path)
    run = _run_view(bundle, events, _Redactions.from_bundle(bundle))
    subtitle = f"Bundle exported {run.exported_at}" if run.exported_at else ""
    title = "Sentinel snapshot" if run.shared else "SMonitor diagnostics"
    return _write_document(output_path, _page(title, subtitle, _run_sections(run)))


def _write_document(output_path, document):
    destination = Path(output_path)
    created = False
    try:
        destination.parent.mkdir(parents=True, exist_ok=True)
        with destination.open("x", encoding="utf-8", errors="replace") as stream:
            created = True
            stream.write(document)
    except FileExistsError as error:
        raise BundleRenderError("SMONITOR-BUNDLE-RENDER-EXISTS") from error
    except OSError as error:
        if created:
            try:
                destination.unlink(missing_ok=True)
            except OSError as cleanup_error:
                raise BundleRenderError("SMONITOR-BUNDLE-RENDER-WRITE") from cleanup_error
        raise BundleRenderError("SMONITOR-BUNDLE-RENDER-WRITE") from error
    return destination
