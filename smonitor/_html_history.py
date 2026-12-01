"""Build the standalone Sentinel view of two saved runs."""

from __future__ import annotations

from sys import float_info

from ._bundle_input import _load_inputs, _mapping, _Redactions
from ._html_report import (
    _cards,
    _count,
    _html,
    _page,
    _run_sections,
    _run_view,
    _table,
    _write_document,
)
from .bundle import _identity_deltas
from .guidance import _load_guidance

_PROFILING_NAMES_HIDDEN = "Source redaction hides named profiling entries."
_P95_TAIL_SAMPLE_COUNT = 20

_HISTORY_STYLE = """
  main { max-width: 86rem; }
  .run-pair { display: grid; gap: .75rem; margin: 1rem 0;
              grid-template-columns: repeat(auto-fit, minmax(min(100%, 17rem), 1fr)); }
  .run-pair div { background: white; border: 1px solid #c9d5e5; border-radius: .75rem;
                  padding: .85rem 1rem; }
  .run-pair dd { font-size: 1rem; }
  nav { display: flex; flex-wrap: wrap; gap: .5rem; margin: 1rem 0; }
  nav a { color: #193e70; background: #e5edfa; padding: .45rem .85rem; border-radius: .5rem;
          font-weight: 600; text-underline-offset: .18em; }
  nav a:hover { background: #cfdef4; }
  input, select { font: inherit; color: inherit; border: 1px solid #8c9fba;
                  border-radius: .45rem; padding: .45rem .65rem; background: white; }
  input:focus-visible, select:focus-visible, nav a:focus-visible {
    outline: 2px solid #2359a3; outline-offset: 2px;
  }
  .filters:not([hidden]) { display: flex; flex-wrap: wrap; align-items: flex-end; gap: .75rem;
                            margin: 1rem 0 .5rem; }
  .filters label { display: grid; gap: .3rem; font-weight: 600; }
  .filters input { width: min(21rem, 75vw); }
  .filters select { appearance: none; padding-inline-end: 2rem;
                    background: linear-gradient(45deg, transparent 50%, #405574 50%) right 14px center / 6px 6px no-repeat,
                                linear-gradient(135deg, #405574 50%, transparent 50%) right 8px center / 6px 6px no-repeat white; }
  .scope, .filter-result { margin: .35rem 0 .75rem; color: #405574; }
  #incident-comparison td:first-child { font-weight: 650; }
  #incident-comparison .metrics div { border-top: 3px solid #5179ac; }
  #incident-comparison .metrics div:nth-child(2) { border-top-color: #a4611a; }
  #incident-comparison .metrics div:nth-child(3) { border-top-color: #64768d; }
  .run-detail { padding-top: 1.5rem; border-top: 1px solid #c9d5e5; }
  .run-detail h3 { font-size: 1.1rem; margin: 0 0 .75rem; }
"""

_FILTER_SCRIPT = """
const section = document.getElementById("incident-comparison");
const filters = section.querySelector(".filters");
if (filters) {
  const query = filters.querySelector("input");
  const status = filters.querySelector("select");
  const rows = Array.from(section.querySelectorAll('.table[aria-labelledby="comparison-title"] tbody tr'));
  const result = section.querySelector(".filter-result");
  function filterRows() {
    const text = query.value.trim().toLowerCase();
    let matches = 0;
    for (const row of rows) {
      const sameStatus = !status.value || row.cells[0].textContent === status.value;
      row.hidden = !sameStatus || !row.textContent.toLowerCase().includes(text);
      if (!row.hidden) matches += 1;
    }
    result.textContent = matches
      ? `Showing ${matches} of ${rows.length} incident groups`
      : "No incident groups match these filters.";
  }
  query.addEventListener("input", filterRows);
  status.addEventListener("change", filterRows);
  filters.hidden = false;
  filterRows();
}
"""

_PROFILING_ORDER_SCRIPT = """
(() => {
  const control = document.getElementById('profiling-order');
  if (!control) return;
  const table = control.closest('section').querySelector('table');
  const body = table.tBodies[0];
  const rows = Array.from(body.rows);
  const byIncrease = control.dataset.increaseOrder.split(' ').map(index => rows[Number(index)]);
  const headers = table.tHead.rows[0].cells;
  function reorder() {
    const byChange = control.value === 'increase';
    for (const row of byChange ? byIncrease : rows) body.append(row);
    headers[byChange ? 2 : 3].removeAttribute('aria-sort');
    headers[byChange ? 3 : 2].setAttribute('aria-sort', 'descending');
  }
  control.addEventListener('change', reorder);
  headers[2].setAttribute('aria-sort', 'descending');
  control.parentElement.hidden = false;
})();
"""


def _comparison_evidence(previous, current, previous_counts, current_counts):
    rows = [
        (
            label,
            _count(run.report.get("events_buffered")),
            None if run.shared else len(run.events),
            counts,
        )
        for label, run, counts in (
            ("Previous", previous, previous_counts),
            ("Current", current, current_counts),
        )
    ]
    return '<h3 id="comparison-evidence">Comparison evidence</h3>' + _table(
        ("Run", "Retained events", "Event rows shown", "Available counts"),
        rows,
        section="comparison-evidence",
        empty="No comparison evidence is available.",
    )


def _code_count_evidence(run, redactions):
    if "code" in redactions.fields:
        return "Code counts redacted"
    if run.code_counts is None:
        return "Code counts unavailable"
    return "Selected code counts" if run.shared else "Retained code counts"


def _fingerprint_counts_available(run):
    return run.fingerprints is not None and all(
        _count(count) is not None for count in run.fingerprints.values()
    )


def _incident_comparison(current, previous, redactions):
    if current.shared or previous.shared:
        evidence = _comparison_evidence(
            previous,
            current,
            _code_count_evidence(previous, redactions),
            _code_count_evidence(current, redactions),
        )
        return evidence + _compare_shared_codes(current, previous)
    if "fingerprint" in redactions.fields:
        hidden = "Fingerprint counts redacted"
        evidence = _comparison_evidence(previous, current, hidden, hidden)
        return evidence + (
            '<p class="empty">Fingerprint redaction limits comparison to the run summaries.</p>'
        )
    available = "Retained fingerprint counts"
    unavailable = "Fingerprint counts unavailable"
    previous_available = _fingerprint_counts_available(previous)
    current_available = _fingerprint_counts_available(current)
    evidence = _comparison_evidence(
        previous,
        current,
        available if previous_available else unavailable,
        available if current_available else unavailable,
    )
    if not (previous_available and current_available):
        return evidence + (
            '<p class="empty">This view needs retained fingerprint counts from both bundles.</p>'
        )

    current_rows = {row[2]: row for row in current.incidents}
    previous_rows = {row[2]: row for row in previous.incidents}
    identified = current_rows.keys() | previous_rows.keys()
    current_counts, previous_counts = (
        {key: count for key, count in run.fingerprints.items() if count and key in identified}
        for run in (current, previous)
    )
    comparison = _identity_deltas(current_counts, previous_counts, {}, {})
    groups = (
        ("New", comparison["new_fingerprints"]),
        ("Recurrent", comparison["recurrent_fingerprints"]),
        ("Previous only", comparison["disappeared_fingerprints"]),
    )
    metrics = _cards((label, len(fingerprints)) for label, fingerprints in groups)
    rows = []
    for status, fingerprints in groups:
        for fingerprint in fingerprints:
            counts = comparison["fingerprint_delta"][fingerprint]
            info = current_rows.get(fingerprint) or previous_rows[fingerprint]
            code, source, _, _, _, hints = info
            rows.append(
                (
                    status,
                    code,
                    source,
                    fingerprint,
                    counts["before"],
                    counts["after"],
                    f"{counts['delta']:+}",
                    hints,
                )
            )
    table = _table(
        ("Status", "Code", "Source", "Fingerprint", "Previous", "Current", "Change", "Hints"),
        rows,
        section="comparison-title",
        empty="No coded incident groups are available in these retained snapshots.",
    )
    filters = (
        """
<div class="filters" hidden>
  <label>Search incidents <input type="search" placeholder="Code, source, or fingerprint"></label>
  <label>Status
    <select>
      <option value="">All incident groups</option>
      <option>New</option><option>Recurrent</option><option>Previous only</option>
    </select>
  </label>
</div>
<p class="filter-result" aria-live="polite"></p>
"""
        if rows
        else ""
    )
    return (
        evidence
        + '<p class="scope">Counts describe retained snapshots. Each group has a code in at least '
        "one bundle.</p>" + metrics + filters + table
    )


def _compare_shared_codes(current, previous):
    codes = set()
    for run in (previous, current):
        if run.shared:
            codes.update(run.code_counts or {})
    rows = []
    for code in sorted(codes):
        values = []
        for run in (previous, current):
            default = None if run.shared else 0
            values.append(
                run.code_counts.get(code, default) if run.code_counts is not None else None
            )
        before, after = values
        change = f"{after - before:+d}" if before is not None and after is not None else None
        rows.append((code, before, after, change))
    return '<p class="scope">Counts cover retained events for the selected codes.</p>' + _table(
        ("Code", "Previous", "Current", "Change"),
        rows,
        section="comparison-title",
        empty="No shared diagnostic counts are available.",
    )


def _p95(timing):
    value = _mapping(timing).get("p95_ms")
    return value if type(value) in (int, float) and 0 <= value <= float_info.max else None


def _duration(value, *, signed=False):
    if value is None:
        return None
    return f"{value:+.3f}" if signed else f"{value:.3f}"


def _sample_counts(timing):
    timing = _mapping(timing)
    recorded = _count(timing.get("count"))
    sampled = _count(timing.get("sample_count"))
    if recorded is None or (sampled is not None and sampled > recorded):
        sampled = None
    return sampled, recorded


def _samples(timing):
    sampled, recorded = _sample_counts(timing)
    if recorded is None:
        return None
    return f"{sampled if sampled is not None else '—'} / {recorded}"


def _profiling_evidence(previous, current, change):
    if change is None:
        return "Unpaired P95"
    before, _ = _sample_counts(previous)
    after, _ = _sample_counts(current)
    if before is None or after is None:
        return "Sample counts unavailable"
    if min(before, after) < _P95_TAIL_SAMPLE_COUNT:
        return f"Fewer than {_P95_TAIL_SAMPLE_COUNT} samples"
    return f"At least {_P95_TAIL_SAMPLE_COUNT} samples per run"


def _hide_profiling_names(redactions):
    return "source" in redactions.fields or "human_summary.source" in redactions.fields


def _profiling_order(changes):
    if len(changes) < 2 or all(change is None for change in changes):
        return ""

    def order(index):
        change = changes[index]
        return change is None, -(change or 0)

    by_increase = " ".join(map(str, sorted(range(len(changes)), key=order)))
    return f"""
<label hidden>Order by
  <select id="profiling-order" data-increase-order="{by_increase}">
    <option value="current">Current P95</option>
    <option value="increase">Largest P95 increase</option>
  </select>
</label>"""


def _profiling(current, previous, redactions):
    if _hide_profiling_names(redactions):
        return f'<p class="empty">{_PROFILING_NAMES_HIDDEN}</p>'
    current_timings = _mapping(current.report.get("timings"))
    previous_timings = _mapping(previous.report.get("timings"))
    rows = []
    for name in current_timings.keys() | previous_timings.keys():
        before = _p95(previous_timings.get(name))
        after = _p95(current_timings.get(name))
        if before is not None or after is not None:
            rows.append((name, before, after))
    rows.sort(key=lambda row: (row[2] is None, -(row[2] or 0), -(row[1] or 0), row[0]))
    changes = [
        after - before if before is not None and after is not None else None
        for _, before, after in rows
    ]
    table = _table(
        (
            "Function or span",
            "Previous P95 (ms)",
            "Current P95 (ms)",
            "Change (ms)",
            "Previous samples / calls",
            "Current samples / calls",
            "Sample evidence",
        ),
        [
            (
                name,
                _duration(before),
                _duration(after),
                _duration(change, signed=True),
                _samples(previous_timings.get(name)),
                _samples(current_timings.get(name)),
                _profiling_evidence(previous_timings.get(name), current_timings.get(name), change),
            )
            for (name, before, after), change in zip(rows, changes, strict=True)
        ],
        section="profiling-title",
        empty="Neither bundle contains P95 timing samples.",
    )
    return (
        f'<p class="scope">Compare matching workloads. Fewer than {_P95_TAIL_SAMPLE_COUNT} '
        "samples leave less than one sample in the nominal upper 5%.</p>"
        + _profiling_order(changes)
        + table
    )


def render_comparison(
    bundle_path,
    previous_path,
    output_path,
    *,
    events_path=None,
    previous_events_path=None,
    guidance_path=None,
):
    """Write a standalone comparison of two rich support bundles."""
    current_bundle, current_events = _load_inputs(bundle_path, events_path)
    previous_bundle, previous_events = _load_inputs(previous_path, previous_events_path)
    redactions = _Redactions.from_bundle(current_bundle).combine(
        _Redactions.from_bundle(previous_bundle)
    )
    guidance = _load_guidance(guidance_path)
    current = _run_view(current_bundle, current_events, redactions, guidance=guidance)
    previous = _run_view(previous_bundle, previous_events, redactions, guidance=guidance)
    return _write_document(output_path, _comparison_page(current, previous, redactions))


def _comparison_page(
    current, previous, redactions, *, subtitle="Local SMonitor run comparison", navigation=""
):
    guidance_links = "".join(
        f'<a href="#{label.lower()}-guidance">{label} run guidance</a>'
        for label, run in (("Current", current), ("Previous", previous))
        if run.guidance
    )
    content = f"""
{navigation}
<dl class="run-pair">
  <div><dt>Current bundle export</dt><dd>{_html(current.exported_at)}</dd></div>
  <div><dt>Previous bundle export</dt><dd>{_html(previous.exported_at)}</dd></div>
</dl>
<nav aria-label="Report sections">
  <a href="#incident-comparison">Incidents</a>
  {guidance_links}
  <a href="#profiling-title">Profiling</a>
  <a href="#current-run">Current run</a>
  <a href="#previous-run">Previous run</a>
</nav>
<section id="incident-comparison" aria-labelledby="comparison-title">
  <h2 id="comparison-title">Incident comparison</h2>
  {_incident_comparison(current, previous, redactions)}
</section>
<section>
  <h2 id="profiling-title">Profiling</h2>
  {_profiling(current, previous, redactions)}
</section>
<section class="run-detail">
  <h2 id="current-run">Current run</h2>
  {_run_sections(current, "current-")}
</section>
<section class="run-detail">
  <h2 id="previous-run">Previous run</h2>
  {_run_sections(previous, "previous-")}
</section>"""
    return _page(
        "Sentinel",
        subtitle,
        content,
        style=_HISTORY_STYLE,
        script=_FILTER_SCRIPT + _PROFILING_ORDER_SCRIPT,
    )
