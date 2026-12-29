"""Check attempt-scoped guidance for people and tools."""

import json
import sys
from html import escape

import pytest

from smonitor import cli, guidance
from smonitor._diagnostics import BundleRenderError

_SELECTION = {"previous_correlation_id": "private-first", "correlation_id": "private-next"}


def _row(attempt, argument="threshold", cause="private-detail"):
    return {
        "correlation_id": f"private-{attempt}",
        "code": "DEMO",
        "source": "demo.contacts",
        "message": "private-message",
        "extra": {"argument": argument, "cause_code": cause, "causal_chain": ["private-trace"]},
    }


def _write(path, data):
    path.write_text(json.dumps(data), encoding="utf-8")
    return path


@pytest.fixture
def rules(tmp_path):
    return _write(
        tmp_path / "rules.json",
        [
            {
                "code": "DEMO",
                "source": "demo.contacts",
                "argument": arg,
                "action": f"Check <{arg}> & retry.",
                "documentation": "https://example.org/contacts?a=1&b=2",
            }
            for arg in ("threshold", "output", "selection", "unrelated")
        ],
    )


def test_attempts_in_one_session_keep_actions_and_causes_separate(tmp_path, rules, monkeypatch):
    first = _row("first", cause="UNIT")
    again = _row("next", cause="FORMAT")
    bundle = _write(
        tmp_path / "session.json",
        {
            "events": [
                _row("next", "selection"),
                first,
                again,
                _row("other", "unrelated", "UNIT"),
                _row("first", cause="FORMAT"),
                _row("next", cause=["UNIT"]),
                {**first, "correlation_id": []},
            ],
            "report": {"blocking_incidents": [first, again]},
            "triage": {"actionable_incidents": [_row("first", "output")]},
        },
    )
    reads = []
    load = guidance._load_inputs

    def record_read(path, events):
        reads.append(path)
        return load(path, events)

    monkeypatch.setattr(guidance, "_load_inputs", record_read)
    result = guidance.compare_attempt_guidance(
        bundle, rules, **_SELECTION, allowed_cause_codes={"UNIT", "FORMAT"}
    )
    assert reads == [bundle]
    assert result["schema"] == "smonitor.attempt-guidance@1"
    assert result["retry_check"] == "not_provided"
    assert result["coverage"]["previous"] == {
        "scope": "correlation_id",
        "event_rows": 2,
        "incident_samples": 2,
        "visible_selectors": 4,
        "status": "matched",
    }
    assert result["coverage"]["current"]["event_rows"] == 3
    assert result["coverage"]["current"]["incident_samples"] == 1
    matches = result["matches"]
    assert [item["rule"]["argument"] for item in matches] == ["threshold", "output", "selection"]
    assert [item["observed"] for item in matches] == ["both", "previous_only", "current_only"]
    assert matches[0]["cause_codes"] == {"previous": ["FORMAT", "UNIT"], "current": ["FORMAT"]}
    assert matches[1]["cause_codes"] == matches[2]["cause_codes"] == {"previous": [], "current": []}
    assert "private" not in json.dumps(result)
    default = guidance.compare_attempt_guidance(bundle, rules, **_SELECTION)
    assert default["matches"][0]["cause_codes"] == {"previous": [], "current": []}


@pytest.mark.parametrize("check", [None, "passed", "failed"])
@pytest.mark.parametrize(
    ("rows", "status"),
    [
        ([], "no_evidence"),
        ([_row("next", "***")], "no_visible_selectors"),
        ([_row("next", "unlisted")], "no_match"),
    ],
)
def test_retry_result_is_independent_of_diagnostics(tmp_path, rules, check, rows, status):
    bundle = _write(tmp_path / "session.json", {"report": {}, "events": [_row("first"), *rows]})
    result = guidance.compare_attempt_guidance(bundle, rules, **_SELECTION, retry_check=check)
    assert result["coverage"]["current"]["status"] == status
    assert result["retry_check"] == (check or "not_provided")
    assert result["matches"][0]["observed"] == "previous_only"


@pytest.mark.parametrize("side", ["previous", "current"])
@pytest.mark.parametrize(
    "hidden",
    [
        "correlation_id",
        "source",
        "code",
        "extra",
        "extra.argument",
        "drop_extra",
        "extra.cause_code",
    ],
)
def test_attempts_combine_omissions_across_explicit_sidecars(tmp_path, rules, side, hidden):
    policy = {"drop_extra": True} if hidden == "drop_extra" else {"redact_fields": [hidden]}

    def source(name, attempt):
        root = tmp_path / name
        root.mkdir()
        bundle = _write(
            root / "bundle.json", {"report": {}, "redactions": policy if name == side else {}}
        )
        return bundle, _write(root / "events.jsonl", _row(attempt, cause="UNIT"))

    previous, old_rows = source("previous", "first")
    current, new_rows = source("current", "next")

    def compare(**kwargs):
        return guidance.compare_attempt_guidance(
            current,
            rules,
            **_SELECTION,
            previous_path=previous,
            allowed_cause_codes=["UNIT"],
            **kwargs,
        )

    assert compare()["matches"] == []
    result = compare(events_path=new_rows, previous_events_path=old_rows)
    assert "UNIT" not in json.dumps(result)
    if hidden == "extra.cause_code":
        assert result["matches"][0]["observed"] == "both"
    else:
        assert result["matches"] == []
        assert all(c["status"] == "redacted" for c in result["coverage"].values())


@pytest.mark.parametrize(
    "invalid",
    [
        {"previous_correlation_id": "private-next"},
        {"correlation_id": "***"},
        {"previous_correlation_id": " "},
        {"previous_events_path": "private.jsonl"},
        {"retry_check": "unknown"},
        {"allowed_cause_codes": "UNIT"},
        {"allowed_cause_codes": ["***"]},
    ],
)
def test_invalid_comparisons_do_not_expose_selectors(invalid):
    with pytest.raises(BundleRenderError) as caught:
        guidance.compare_attempt_guidance("missing", "rules.json", **(_SELECTION | invalid))
    assert caught.value.code == "SMONITOR-BUNDLE-GUIDANCE-COMPARISON"
    assert "private" not in str(caught.value)


def test_guidance_cli_and_offline_report_share_one_selection(tmp_path, rules, capsys, monkeypatch):
    previous = _write(tmp_path / "old.json", {"report": {}})
    sidecar = _write(tmp_path / "old.jsonl", _row("first", cause="UNIT<x>"))
    bundle = _write(tmp_path / "new.json", {"report": {}, "events": [_row("next", "output")]})
    out = tmp_path / "local" / "attempts.html"

    def run(*options):
        monkeypatch.setattr(
            sys,
            "argv",
            [
                "smonitor",
                "guidance",
                str(bundle),
                "--rules",
                str(rules),
                "--correlation-id",
                "private-next",
                "--previous",
                str(previous),
                "--previous-events",
                str(sidecar),
                "--retry-check",
                "passed",
                "--allow-cause-code",
                "UNIT<x>",
                "--out",
                str(out),
                *options,
            ],
        )
        return cli.main()

    assert run() == 2
    assert "SMONITOR-BUNDLE-GUIDANCE-COMPARISON" in capsys.readouterr().err
    args = ("--previous-correlation-id", "private-first")
    assert run(*args) == 0
    response = capsys.readouterr()
    assert response.err == ""
    result = json.loads(response.out)
    assert result["retry_check"] == "passed"
    assert result["matches"][0]["cause_codes"]["previous"] == ["UNIT<x>"]
    page = out.read_text(encoding="utf-8")
    assert "Previous only" in page and "Retry only" in page and "Passed" in page
    assert "UNIT&lt;x&gt;" in page and "UNIT<x>" not in page
    assert "private" not in page + response.out
    for item in result["matches"]:
        assert page.count(escape(item["rule"]["action"])) == 1
        assert escape(item["rule"]["documentation"]) in page
    assert run(*args) == 2
    error = capsys.readouterr()
    assert "SMONITOR-BUNDLE-RENDER-EXISTS" in error.err and not error.out
    assert out.read_text(encoding="utf-8") == page


def test_no_evidence_page_requests_a_check_and_excludes_unmatched_rules(tmp_path, rules):
    from smonitor._html_attempts import render_attempt_guidance

    bundle = _write(tmp_path / "empty.json", {"report": {}})
    result = guidance.compare_attempt_guidance(bundle, rules, **_SELECTION)
    out = render_attempt_guidance(result, tmp_path / "empty.html")
    page = out.read_text(encoding="utf-8")
    assert "Unreported" in page
    assert page.count("No selected evidence") == 2
    assert "Missing diagnostics cannot prove success" in page
    assert "demo.contacts" not in page and "example.org" not in page


@pytest.mark.parametrize("old_is_invalid", [False, True])
def test_attempt_comparison_requires_rich_captures_on_both_sides(tmp_path, rules, old_is_invalid):
    rich = _write(tmp_path / "rich.json", {"report": {}})
    shared = _write(
        tmp_path / "shared.json", {"report": {}, "schema": "smonitor.sentinel-snapshot@1"}
    )
    with pytest.raises(BundleRenderError) as caught:
        guidance.compare_attempt_guidance(
            rich if old_is_invalid else shared,
            rules,
            **_SELECTION,
            previous_path=shared if old_is_invalid else rich,
        )
    assert caught.value.code == "SMONITOR-BUNDLE-GUIDANCE-INPUT"
