"""Index a local history of SMonitor run snapshots."""

from __future__ import annotations

import json
from contextlib import ExitStack
from dataclasses import dataclass
from html import escape
from os import scandir, stat
from os.path import join
from pathlib import Path
from stat import S_ISREG

from ._bundle_input import _bundle_summary, _load_inputs, _mapping, _Redactions
from ._diagnostics import BundleRenderError
from ._html_history import (
    _POLICY_STATUS_LABELS,
    _PROFILING_NAMES_HIDDEN,
    _comparison_page,
    _format_samples,
)
from ._html_report import (
    _count,
    _html,
    _page,
    _retained_codes,
    _run_sections,
    _run_view,
    _shared_provenance,
    _text,
    _timestamp_order,
    _write_document,
)
from ._profiling_comparison import (
    _hide_profiling_names,
    _omitted_timing_records,
    _p95,
    _sample_counts,
)
from ._profiling_policy import _evaluate_policy, _load_policy, _policy_report
from .bundle import _SENTINEL_SNAPSHOT_SCHEMA
from .guidance import _load_guidance

_INDEX_STYLE = """
  .run-filter { margin-bottom: 1rem; }
  .run-filter-controls { display: grid; gap: .7rem 1rem;
                         grid-template-columns: repeat(auto-fit, minmax(min(100%, 13rem), 1fr)); }
  .run-filter label { display: block; font-weight: 650; }
  .run-filter input { width: min(100%, 28rem); margin-top: .3rem; padding: .6rem .75rem;
                      border: 1px solid #8da5c1; border-radius: .45rem; font: inherit; }
  .run-filter :is(input, select):focus-visible { outline: 2px solid #2359a3; outline-offset: 2px; }
  .run-filter p, .code-matches { margin: .45rem 0 0; color: #405574; }
  .code-matches { margin-bottom: .7rem; }
  .saved-runs { display: grid; gap: .85rem; list-style: none; margin: 0; padding: 0; }
  .saved-runs:not(:empty) + .history-empty { display: none; }
  .saved-run { background: white; border: 1px solid #c9d5e5; border-radius: .75rem;
               padding: clamp(.9rem, 3vw, 1.4rem); }
  .reference-run { border-inline-start: 4px solid #5179ac; }
  .run-title { display: flex; flex-wrap: wrap; align-items: baseline; justify-content: space-between;
               gap: .25rem 1rem; }
  .run-title h3 { font-size: 1.15rem; margin: 0; overflow-wrap: anywhere; }
  .run-title p { margin: 0; color: #405574; overflow-wrap: anywhere; }
  .run-provenance { margin: .4rem 0 0; color: #405574; overflow-wrap: anywhere; }
  .run-facts { display: grid; grid-template-columns: repeat(4, minmax(0, 1fr)); gap: .6rem;
               margin: .9rem 0; border-block: 1px solid #dce5f0; padding: .7rem 0; }
  .run-facts dd { font-size: 1.25rem; }
  .history-nav, .run-actions { display: flex; flex-wrap: wrap; align-items: baseline; gap: .55rem 1rem; }
  .history-nav { margin-top: 1rem; }
  .history-nav a, .run-actions a { color: #193e70; font-weight: 600; text-underline-offset: .2em; }
  .history-nav a:focus-visible, .run-actions a:focus-visible { outline: 2px solid #2359a3; outline-offset: 3px; }
  .reference-label { color: #284f82; font-weight: 650; }
  @media (max-width: 34rem) { .run-facts { grid-template-columns: repeat(2, minmax(0, 1fr)); } }
"""

_INDEX_LINK = '<a href="index.html">All runs</a>'

_PROFILING_STYLE = """
  .profiling-history { margin-top: 2rem; padding: 1rem; background: white;
                       border: 1px solid #c9d5e5; border-radius: .75rem; }
  .profiling-history summary { font-size: 1.3rem; font-weight: 650; cursor: pointer; }
  .profiling-controls { margin-top: .85rem; }
  .profiling-controls label { display: block; font-weight: 650; }
  .profiling-controls select, .run-facet select { width: min(100%, 28rem); margin-top: .3rem;
    appearance: none; padding: .6rem 2.25rem .6rem .75rem; font: inherit; color: inherit;
    border: 1px solid #8da5c1; border-radius: .45rem;
    background: linear-gradient(45deg, transparent 50%, #405574 50%) right 15px center / 6px 6px no-repeat,
                linear-gradient(135deg, #405574 50%, transparent 50%) right 9px center / 6px 6px no-repeat white; }
  .profiling-history :focus-visible { outline: 2px solid #2359a3; outline-offset: 3px; }
  .profiling-note { margin: .55rem 0 0; color: #405574; }
  .profiling-runs { list-style: none; margin: 0; padding: 0; }
  .profiling-run { border-top: 1px solid #dce5f0; padding: .7rem 0; }
  .profiling-run:first-child { margin-top: .85rem; }
  .profiling-run a { font-weight: 650; color: #193e70; overflow-wrap: anywhere; text-underline-offset: .2em; }
  .profiling-run .reference-label { margin-inline-start: .5rem; }
  .profiling-facts { margin: .45rem 0 0; display: grid; gap: .4rem;
                     grid-template-columns: repeat(3, minmax(0, 1fr)); }
  .profiling-facts div { display: flex; flex-direction: column; justify-content: space-between; }
  .profiling-facts dd { font-size: 1.15rem; }
  .profiling-bar { height: .35rem; margin-top: .5rem; border-radius: .25rem;
                   background: #e9eff8; overflow: hidden; }
  .profiling-bar span { display: block; height: 100%; background: #5179ac; }
"""

_PROFILING_PANEL = """
<details class="profiling-history" hidden>
  <summary>Profiling history</summary>
  <div class="profiling-controls">
    <label for="profiling-entry">Function or span</label>
    <select id="profiling-entry"></select>
    <p class="profiling-note" role="status"></p>
  </div>
  <ul class="profiling-runs"></ul>
</details>
<template id="profiling-row">
  <li class="profiling-run">
    <a class="profiling-link"></a><span class="reference-label" hidden>Reference</span>
    <dl class="profiling-facts">
      <div><dt>P95 (ms)</dt><dd class="profiling-p95">—</dd></div>
      <div><dt>Vs reference (ms)</dt><dd class="profiling-change">—</dd></div>
      <div><dt>Samples / calls</dt><dd class="profiling-samples">—</dd></div>
    </dl>
    <div class="profiling-bar" aria-hidden="true" hidden><span></span></div>
  </li>
</template>"""

_PROFILING_SCRIPT = """
const profiling = document.querySelector('.profiling-history');
const entrySelect = document.getElementById('profiling-entry');
const profileNote = profiling.querySelector('.profiling-note');
const profileList = profiling.querySelector('.profiling-runs');
const profileRow = document.getElementById('profiling-row').content.firstElementChild;
const profilingCards = new WeakMap();
let profilingRequest;

function showProfiling(runs, timingFor) {
  profileList.replaceChildren();
  const points = runs.map(run => {
    const [p95, samples] = timingFor(run) ?? [null, null];
    return {...run, p95, samples};
  });
  const baseline = points.find(point => point.reference)?.p95 ?? null;
  const maximum = points.reduce((value, point) => Math.max(value, point.p95 ?? 0), 0);
  for (const point of points) {
    const row = profileRow.cloneNode(true);
    const link = row.querySelector('.profiling-link');
    link.textContent = point.name;
    link.href = point.href;
    row.querySelector('.reference-label').hidden = !point.reference;
    row.querySelector('.profiling-samples').textContent = point.samples ?? '—';
    if (point.p95 !== null) {
      row.querySelector('.profiling-p95').textContent = point.p95.toFixed(3);
      const bar = row.querySelector('.profiling-bar');
      bar.hidden = false;
      bar.firstElementChild.style.width = maximum ? `${100 * (point.p95 / maximum)}%` : '0%';
      if (baseline !== null) {
        const change = point.p95 - baseline;
        row.querySelector('.profiling-change').textContent = `${change > 0 ? '+' : ''}${change.toFixed(3)}`;
      }
    }
    profileList.append(row);
  }
}

function profilingRun(card) {
  let run = profilingCards.get(card);
  if (!run) {
    run = {
      name: card.querySelector('h3').textContent,
      href: card.querySelector('.run-actions a').getAttribute('href'),
      reference: card.classList.contains('reference-run'),
      timings: new Map(Object.entries(JSON.parse(card.dataset.timings ?? '{}'))),
    };
    profilingCards.set(card, run);
  }
  return run;
}

async function loadProfiling(cards, span) {
  const revision = cards.dataset.revision;
  const request = new AbortController();
  profilingRequest = request;
  try {
    const response = await fetch('profiling?' + new URLSearchParams({span}), {
      cache: 'no-store',
      headers: {'If-Match': revision},
      signal: request.signal,
    });
    if (response.status === 412 || request.signal.aborted) return;
    if (!response.ok) throw new Error();
    const values = new Map(Object.entries(await response.json()));
    if (request.signal.aborted || revision !== cards.dataset.revision ||
        cards !== document.querySelector('.saved-runs') || span !== entrySelect.value) return;
    showProfiling(Array.from(cards.children, profilingRun), run => values.get(run.name));
  } catch {
    if (!request.signal.aborted) profileNote.textContent = refreshStatus.dataset.unavailable;
  }
}

function updateProfiling() {
  const selected = entrySelect.value;
  const cards = document.querySelector('.saved-runs');
  const live = cards.dataset.profilingSpans !== undefined;
  const runs = live ? [] : Array.from(cards.children, profilingRun);
  const names = new Set(live ? JSON.parse(cards.dataset.profilingSpans) : []);
  for (const run of runs) {
    for (const [name, [p95]] of run.timings) {
      if (p95 !== null) names.add(name);
    }
  }
  entrySelect.replaceChildren(new Option('Choose a function or span', ''));
  for (const name of Array.from(names).sort()) entrySelect.add(new Option(name, name));
  entrySelect.value = names.has(selected) ? selected : '';
  entrySelect.disabled = names.size === 0;
  const note = cards.dataset.profilingHidden || (
    names.size ? 'Compare matching workloads.' : 'No P95 samples in the saved runs.'
  );
  entrySelect.onchange = () => {
    profilingRequest?.abort();
    profileList.replaceChildren();
    profileNote.textContent = note;
    const span = entrySelect.value;
    if (!span) return;
    if (live) loadProfiling(cards, span);
    else showProfiling(runs, run => run.timings.get(span));
  };
  entrySelect.onchange();
}

profiling.hidden = false;
updateProfiling();
"""

_POLICY_FILTER = (
    '<div class="run-facet"><label for="run-policy">Profiling policy result</label>'
    '<select id="run-policy"><option value="">All results</option>'
    + "".join(
        f'<option value="{key}">{label}</option>' for key, label in _POLICY_STATUS_LABELS.items()
    )
    + "</select></div>"
)

_RUN_FILTERS = """
<div class="run-filter" hidden>
  <div class="run-filter-controls">
    <div>
      <label for="run-code">Filter by diagnostic code</label>
      <input type="search" id="run-code" autocomplete="off" spellcheck="false">
    </div>
    <div class="run-facet" hidden>
      <label for="run-version">Recorded SMonitor version</label>
      <select id="run-version"></select>
    </div>
    <div class="run-facet" hidden>
      <label for="run-environment">Environment</label>
      <select id="run-environment"></select>
    </div>
    {policy_filter}
  </div>
  <p id="run-filter-result" role="status"></p>
</div>"""

_FILTER_SCRIPT = """
const codeSearch = document.getElementById('run-code');
const filterResult = document.getElementById('run-filter-result');
const policyFilter = document.getElementById('run-policy');
const facets = [
  {key: 'version', select: document.getElementById('run-version'), all: 'All versions'},
  {key: 'environment', select: document.getElementById('run-environment'), all: 'All environments'},
];

function facetValue(run, key) {
  const value = run.dataset[key];
  return value === undefined ? 'missing' : `known:${value}`;
}

function filterRuns() {
  const query = codeSearch.value.trim().toUpperCase();
  const policyStatus = policyFilter?.value;
  const runs = document.querySelectorAll('.saved-run');
  const active = Boolean(query || policyStatus) || facets.some(facet => facet.select.value);
  let matches = 0;
  let unavailable = 0;
  for (const run of runs) {
    const detail = run.querySelector('.code-matches');
    const data = run.dataset.codeCounts;
    const inScope = (!policyStatus || run.dataset.policyStatus === policyStatus) &&
      facets.every(({key, select}) => !select.value || select.value === facetValue(run, key));

    let count = 0;
    let covered = !run.dataset.shared;
    if (inScope && query && data !== undefined) {
      for (const [code, events] of Object.entries(JSON.parse(data))) {
        if (code.toUpperCase().includes(query)) {
          count += events;
          covered = true;
        }
      }
    }
    if (inScope && query && (data === undefined || !covered)) unavailable += 1;
    run.hidden = !inScope || (Boolean(query) && count === 0);
    if (!run.hidden) matches += 1;
    detail.hidden = count === 0;
    detail.textContent = count > 0 ? `${count} matching retained ${count === 1 ? 'event' : 'events'}` : '';
  }
  const coverage = unavailable ? ` Code counts unavailable for ${unavailable} ${unavailable === 1 ? 'run' : 'runs'}.` : '';
  filterResult.textContent = active ? `${matches} of ${runs.length} runs match.${coverage}` : '';
}

function updateRunFilters() {
  const runs = [...document.querySelectorAll('.saved-run')];
  for (const {key, select, all} of facets) {
    const selected = select.value;
    const values = new Set(runs.map(run => facetValue(run, key)));
    if (selected) values.add(selected);
    const known = [...values].filter(value => value !== 'missing');
    known.sort((a, b) => a.localeCompare(b, 'en', {numeric: true}));
    select.closest('.run-facet').hidden = known.length === 0 && !selected;
    const options = ['', ...known];
    if (values.has('missing')) options.push('missing');
    const changed = select.options.length !== options.length ||
      options.some((value, index) => select.options[index].value !== value);
    if (changed) {
      const available = known.map(value => new Option(value.slice(6), value));
      if (values.has('missing')) available.push(new Option('Unrecorded', 'missing'));
      select.replaceChildren(new Option(all, ''), ...available);
      select.value = selected;
    }
  }
  filterRuns();
}

codeSearch.addEventListener('input', filterRuns);
policyFilter?.addEventListener('change', filterRuns);
for (const {select} of facets) select.addEventListener('change', filterRuns);
codeSearch.closest('.run-filter').hidden = false;
updateRunFilters();
"""


def _history_bundles(directory, reference, *, allow_incomplete=False):
    """Find saved bundles and retain the file metadata used to identify them."""
    bundles = {}
    try:
        with scandir(Path(directory)) as folders:
            for folder in folders:
                try:
                    is_directory = folder.is_dir()
                except OSError:
                    is_directory = Path(folder.path).is_dir()
                if not is_directory:
                    continue
                path = join(folder.path, "bundle.json")
                try:
                    metadata = stat(path)
                except (FileNotFoundError, NotADirectoryError):
                    continue
                except OSError:
                    # Keep pathlib's handling of other lookup errors across Python versions.
                    if Path(path).is_file():
                        raise
                    continue
                if S_ISREG(metadata.st_mode):
                    bundles[folder.name] = (Path(path), metadata)
    except OSError as error:
        raise BundleRenderError("SMONITOR-BUNDLE-HISTORY-INVALID") from error
    if not allow_incomplete:
        if not bundles:
            raise BundleRenderError("SMONITOR-BUNDLE-HISTORY-INVALID")
        if reference not in bundles:
            raise BundleRenderError("SMONITOR-BUNDLE-HISTORY-REFERENCE")
    return bundles


def _read_run(name, path, include_event_files, *, require_receipt=False):
    try:
        return _load_inputs(
            path, None, include_event_file=include_event_files, require_receipt=require_receipt
        )
    except BundleRenderError as error:
        code = (
            "SMONITOR-BUNDLE-TEAM-RECEIPT"
            if require_receipt
            else "SMONITOR-BUNDLE-HISTORY-RUN-INVALID"
        )
        raise BundleRenderError(code, run=repr(name)) from error


def _read_history(
    inputs, include_event_files, *, require_receipt=False, guidance=None, redactions=None
):
    captures = {}
    if redactions is None:
        redactions = _Redactions((), False, False)
    for name, path in sorted(inputs.items()):
        bundle, events = _read_run(name, path, include_event_files, require_receipt=require_receipt)
        redactions = redactions.combine(_Redactions.from_bundle(bundle))
        captures[name] = (bundle, events)
    views = {
        name: _run_view(bundle, events, redactions, guidance=guidance)
        for name, (bundle, events) in captures.items()
    }
    return views, redactions


def _export_order(item):
    name, view = item
    missing, instant = _timestamp_order(view.exported_at)
    return not missing, instant, name


def _history_nav(additional_link=""):
    return f'<nav class="history-nav" aria-label="Saved runs">{_INDEX_LINK}{additional_link}</nav>'


def _timing_data(timings):
    entries = {}
    for name, timing in timings.items():
        p95, samples = _p95(timing), _format_samples(*_sample_counts(timing))
        if name and name != "***" and (p95 is not None or samples is not None):
            entries[name] = (p95, samples)
    return entries


@dataclass(frozen=True)
class _IndexRun:
    exported_at: str | None
    facts: tuple[tuple[str, int | str | None], ...]
    code_counts: dict[str, int] | None
    timings: dict
    shared: bool
    version: str | None
    environment: str | None
    policy_report: dict | None


def _summarize_run(report, exported_at, code_counts, shared, provenance, *, profiling_policy=None):
    timings = _mapping(report.get("timings"))
    profiling = (
        "Available" if any(_p95(timing) is not None for timing in timings.values()) else None
    )
    facts = (
        ("Warnings", _count(report.get("warnings_total"))),
        ("Errors", _count(report.get("errors_total"))),
        ("Retained events", _count(report.get("events_buffered"))),
        ("Profiling", profiling),
    )
    if omitted := _omitted_timing_records(report):
        facts += (("Omitted timing records", omitted),)
    metadata = dict(provenance)
    environment = " · ".join(
        metadata[label] for label in ("Python", "Platform") if label in metadata
    )
    return _IndexRun(
        exported_at,
        facts,
        code_counts,
        _timing_data(timings),
        shared,
        metadata.get("Recorded SMonitor version"),
        environment or None,
        _policy_report(report, profiling_policy) if profiling_policy is not None else None,
    )


def _read_index_run(
    name, path, include_event_files, *, require_receipt=False, profiling_policy=None
):
    bundle, _ = _read_run(name, path, include_event_files, require_receipt=require_receipt)
    report = bundle["report"]
    summary = _bundle_summary(bundle)
    shared = bundle.get("schema") == _SENTINEL_SNAPSHOT_SCHEMA
    run = _summarize_run(
        report,
        _text(bundle.get("generated_at")),
        _retained_codes(summary, (), include_zero=shared),
        shared,
        _shared_provenance(bundle) if shared else (),
        profiling_policy=profiling_policy,
    )
    return run, _Redactions.from_bundle(bundle)


def _run_card(
    name,
    run,
    details_file,
    comparison_file,
    *,
    reference,
    profiling_hidden,
    codes_hidden,
    policy_status=None,
    embed_timings=True,
):
    metrics = "".join(
        f"<div><dt>{label}</dt><dd>{_html(value)}</dd></div>" for label, value in run.facts
    )
    if name == reference:
        action = '<span class="reference-label">Reference run</span>'
        style = "saved-run reference-run"
    elif comparison_file:
        action = f'<a href="{comparison_file}">Compare with reference</a>'
        style = "saved-run"
    else:
        action = ""
        style = "saved-run"
    codes = ""
    if not codes_hidden and run.code_counts is not None:
        counts = escape(json.dumps(run.code_counts, sort_keys=True), quote=True)
        codes = f' data-code-counts="{counts}"'
    timing_attr = (
        f' data-timings="{escape(json.dumps(run.timings, sort_keys=True), quote=True)}"'
        if embed_timings and not profiling_hidden and run.timings
        else ""
    )
    shared_attr = ' data-shared="true"' if run.shared else ""
    facets = ""
    if policy_status is not None:
        facets = f' data-policy-status="{policy_status}"'
        metrics += (
            f"<div><dt>Profiling policy</dt><dd>{_POLICY_STATUS_LABELS[policy_status]}</dd></div>"
        )
    provenance = ""
    if run.shared:
        metadata = ["Shared snapshot"]
        if run.version is not None:
            facets += f' data-version="{escape(run.version, quote=True)}"'
            metadata.append(f"SMonitor {escape(run.version)}")
        if run.environment is not None:
            facets += f' data-environment="{escape(run.environment, quote=True)}"'
            metadata.append(escape(run.environment))
        provenance = f'<p class="run-provenance">{" · ".join(metadata)}</p>'

    return f"""
<li class="{style}"{codes}{timing_attr}{shared_attr}{facets}>
  <div class="run-title"><h3>{escape(name)}</h3><p>Exported {_html(run.exported_at)}</p></div>
  {provenance}
  <dl class="run-facts">{metrics}</dl>
  <p class="code-matches" hidden></p>
  <div class="run-actions"><a href="{details_file}">View run</a>{action}</div>
</li>"""


def _run_links(identifiers, reference):
    return {
        name: (
            f"run-{key}.html",
            f"compare-{key}.html" if reference is not None and name != reference else None,
        )
        for name, key in identifiers
    }


def _policy_statuses(views, reference, redactions, policy):
    if policy is None:
        return {}
    if reference is None:
        return dict.fromkeys(views, "insufficient_evidence")
    previous = views[reference].policy_report
    return {
        name: _evaluate_policy(run.policy_report, previous, redactions, policy)["status"]
        for name, run in views.items()
        if name != reference
    }


def _profiling_spans(views, redactions):
    if _hide_profiling_names(redactions):
        return []
    return sorted(
        {
            name
            for run in views.values()
            for name, (p95, _) in run.timings.items()
            if p95 is not None
        }
    )


def _index_update(views, name, reference, link, redactions, revision, *, profiling_policy=None):
    run = views[name]
    order = _export_order((name, run))
    position = sum(_export_order(item) > order for item in views.items())
    compared = {name: run}
    if reference is not None:
        compared[reference] = views[reference]
    policy_status = _policy_statuses(compared, reference, redactions, profiling_policy).get(name)
    card = _run_card(
        name,
        run,
        *link,
        reference=reference,
        profiling_hidden=_hide_profiling_names(redactions),
        codes_hidden="code" in redactions.fields,
        policy_status=policy_status,
        embed_timings=False,
    )
    return {
        "revision": revision,
        "run": link[0],
        "position": position,
        "card": card,
        "spans": _profiling_spans(views, redactions),
    }


def _index_page(
    views,
    reference,
    links,
    redactions,
    *,
    refresh_script="",
    status="",
    revision="",
    profiling_policy=None,
):
    profiling_hidden = _hide_profiling_names(redactions)
    live = bool(refresh_script)
    policy_statuses = _policy_statuses(views, reference, redactions, profiling_policy)
    cards = [
        _run_card(
            name,
            run,
            *links[name],
            reference=reference,
            profiling_hidden=profiling_hidden,
            codes_hidden="code" in redactions.fields,
            policy_status=policy_statuses.get(name),
            embed_timings=not live,
        )
        for name, run in sorted(views.items(), key=_export_order, reverse=True)
    ]
    attributes = f' data-profiling-hidden="{_PROFILING_NAMES_HIDDEN}"' if profiling_hidden else ""
    if revision:
        attributes += f' data-revision="{escape(revision, quote=True)}"'
    if live:
        spans = escape(json.dumps(_profiling_spans(views, redactions)), quote=True)
        attributes += f' data-profiling-spans="{spans}"'
    filters = _RUN_FILTERS.format(
        policy_filter=_POLICY_FILTER if profiling_policy is not None else ""
    )
    content = (
        f'{_PROFILING_PANEL}<section><h2>Saved runs</h2>{status}{filters}<ul class="saved-runs"{attributes}>'
        + "".join(cards)
        + '</ul><p class="empty history-empty">No saved runs are visible.</p></section>'
    )
    subtitle = (
        f"Reference run {reference}" if reference is not None else "Reference run unavailable"
    )
    return _page(
        "Sentinel history",
        subtitle,
        content,
        style=_INDEX_STYLE + _PROFILING_STYLE,
        script=refresh_script + _FILTER_SCRIPT + _PROFILING_SCRIPT,
        local_refresh=live,
    )


def _details_page(name, run, comparison_file):
    link = f'<a href="{comparison_file}">Compare with reference</a>' if comparison_file else ""
    title = "Sentinel snapshot" if run.shared else "SMonitor diagnostics"
    return _page(title, name, _history_nav(link) + _run_sections(run), style=_INDEX_STYLE)


def _compare_page(name, reference, views, redactions, details_file, *, profiling_policy=None):
    return _comparison_page(
        views[name],
        views[reference],
        redactions,
        subtitle=f"{name} compared with {reference}",
        navigation=_history_nav(f'<a href="{details_file}">View run</a>'),
        profiling_policy=profiling_policy,
    )


def render_history(
    directory,
    reference,
    output_dir,
    *,
    include_event_files=False,
    guidance_path=None,
    profiling_policy_path=None,
) -> Path:
    """Create an offline HTML index with one reference for all run comparisons."""
    guidance = _load_guidance(guidance_path)
    policy = _load_policy(profiling_policy_path)
    bundles = _history_bundles(directory, reference)
    inputs = {name: path for name, (path, _) in bundles.items()}
    views, redactions = _read_history(inputs, include_event_files, guidance=guidance)
    destination = Path(output_dir)
    try:
        destination.mkdir(parents=True)
    except FileExistsError as error:
        raise BundleRenderError("SMONITOR-BUNDLE-RENDER-EXISTS") from error
    except OSError as error:
        raise BundleRenderError("SMONITOR-BUNDLE-RENDER-WRITE") from error

    ordered = sorted(views.items(), key=_export_order, reverse=True)
    links = _run_links(((name, number) for number, (name, _) in enumerate(ordered, 1)), reference)
    try:
        with ExitStack() as cleanup:
            cleanup.callback(destination.rmdir)
            for name, run in ordered:
                details_file, comparison_file = links[name]
                if comparison_file:
                    saved = _write_document(
                        destination / comparison_file,
                        _compare_page(
                            name,
                            reference,
                            views,
                            redactions,
                            details_file,
                            profiling_policy=policy,
                        ),
                    )
                    cleanup.callback(saved.unlink, missing_ok=True)
                saved = _write_document(
                    destination / details_file, _details_page(name, run, comparison_file)
                )
                cleanup.callback(saved.unlink, missing_ok=True)
            path = _write_document(
                destination / "index.html",
                _index_page(
                    {
                        name: _summarize_run(
                            run.report,
                            run.exported_at,
                            run.code_counts,
                            run.shared,
                            run.provenance,
                            profiling_policy=policy,
                        )
                        for name, run in views.items()
                    },
                    reference,
                    links,
                    redactions,
                    profiling_policy=policy,
                ),
            )
            cleanup.pop_all()
    except OSError as error:
        raise BundleRenderError("SMONITOR-BUNDLE-RENDER-WRITE") from error
    return path
