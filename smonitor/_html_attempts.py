"""Offline view of a validated local attempt comparison."""

from html import escape

from ._html_report import _guidance_action, _page, _table, _write_document
from .guidance import _Guidance

_STATUS = {
    "matched": "Local guidance matched",
    "redacted": "Required fields redacted",
    "no_evidence": "No selected evidence",
    "no_visible_selectors": "No complete selectors",
    "no_match": "No matching rule",
}
_CHECKS = {
    "passed": ("Passed", "The caller verified the retry result. Review any remaining diagnostics."),
    "failed": (
        "Failed",
        "Review the retry actions and check the result again after any correction.",
    ),
    "not_provided": ("Unreported", "Check the actual retry result against the expected output."),
}
_ATTEMPTS = (("previous", "Previous"), ("current", "Retry"))


def _action(match):
    action = _guidance_action(_Guidance(**match["rule"]))
    causes = []
    for key, label in _ATTEMPTS:
        if codes := match["cause_codes"][key]:
            values = ", ".join(f"<code>{escape(code)}</code>" for code in codes)
            causes.append(f"<p>{label} reported {values}</p>")
    return f"<li>{action}{''.join(causes)}</li>"


def render_attempt_guidance(result, output_path):
    """Render only the fields selected by compare_attempt_guidance."""
    check, advice = _CHECKS[result["retry_check"]]
    rows = []
    for key, label in _ATTEMPTS:
        coverage = result["coverage"][key]
        rows.append(
            (
                label,
                _STATUS[coverage["status"]],
                coverage["event_rows"],
                coverage["incident_samples"],
                coverage["visible_selectors"],
            )
        )
    table = _table(
        ("Attempt", "Guidance", "Event rows", "Incident samples", "Visible selectors"),
        rows,
        section="coverage",
        empty="",
    )
    content = [
        f"<section><h2>Caller’s retry check · {check}</h2><p>{advice}</p></section>",
        f'<section><h2 id="coverage">Captured evidence</h2>{table}'
        "<p>Rows and samples may overlap. Missing diagnostics cannot prove success.</p></section>",
    ]
    for group, label in (
        ("current_only", "Retry only"),
        ("both", "Both attempts"),
        ("previous_only", "Previous only"),
    ):
        actions = "".join(
            _action(match) for match in result["matches"] if match["observed"] == group
        )
        if actions:
            content.append(
                f'<section><h2>{label}</h2><ul class="guidance">{actions}</ul></section>'
            )
    if not result["matches"]:
        content.append(
            '<p class="empty">Check the selected attempts, visible fields and local rules.</p>'
        )
    page = _page(
        "Sentinel · Attempt comparison",
        "Actions come from local rules. Only explicitly approved, reported cause codes appear here.",
        "".join(content),
    )
    return _write_document(output_path, page)
