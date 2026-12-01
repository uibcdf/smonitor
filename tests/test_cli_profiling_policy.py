import json
import sys

import pytest

from smonitor import cli
from smonitor.bundle import write_bundle
from smonitor.core import manager as manager_module


def _capture(path, timings, *, workload="pilot-512", fields=()):
    report = {"timings": timings}
    if workload is not None:
        report["profiling_meta"] = {"workload_id": workload}
    data = {"report": report, "redactions": {"redact_fields": list(fields)}}
    path.write_text(json.dumps(data), encoding="utf-8")
    return path


def _timing(p95_ms, sample_count=24):
    return {"p95_ms": p95_ms, "sample_count": sample_count, "count": 24}


def _policy(checks):
    return {"schema": "smonitor.profiling-policy@1", "workload_id": "pilot-512", "checks": checks}


def _check(name="trajectory.rmsd"):
    return {"name": name, "max_p95_increase_ms": 4.0, "min_samples": 20}


def _evaluate(monkeypatch, current, previous, policy):
    monkeypatch.setattr(
        sys,
        "argv",
        ["smonitor", "compare", str(current), str(previous), "--profiling-policy", str(policy)],
    )
    return cli.main()


@pytest.mark.parametrize(
    ("timings", "exit_code", "status", "reason"),
    [
        ({"trajectory.rmsd": _timing(14.0)}, 0, "within_tolerance", None),
        ({"trajectory.rmsd": _timing(14.01)}, 1, "outside_tolerance", None),
        (
            {"trajectory.rmsd": _timing(90.0, 19)},
            3,
            "insufficient_evidence",
            "insufficient_samples",
        ),
        (
            {"trajectory.rmsd": _timing(13.0, None)},
            3,
            "insufficient_evidence",
            "sample_counts_unavailable",
        ),
        ({}, 3, "insufficient_evidence", "unpaired_p95"),
    ],
    ids=["at-boundary", "exceeds-boundary", "too-few-samples", "unknown-samples", "missing-span"],
)
def test_profiling_policy_checks_p95_and_samples(
    tmp_path, monkeypatch, capsys, timings, exit_code, status, reason
):
    previous = _capture(tmp_path / "reference.json", {"trajectory.rmsd": _timing(10.0)})
    current = _capture(tmp_path / "candidate.json", timings)
    policy = tmp_path / "criteria.json"
    policy.write_text(json.dumps(_policy([_check()])), encoding="utf-8")

    assert _evaluate(monkeypatch, current, previous, policy) == exit_code

    result = json.loads(capsys.readouterr().out)
    assert result["schema"] == "smonitor.profiling-policy-result@1"
    assert result["status"] == status
    if reason:
        assert result["reason"] == "checks_incomplete"
    (entry,) = result["checks"]
    assert entry["name"] == "trajectory.rmsd" and entry["status"] == status
    assert entry["reason"] == reason
    if status == "within_tolerance":
        assert entry["delta_ms"] == 4.0
        assert entry["previous_samples"] == entry["current_samples"] == 24


@pytest.mark.parametrize(
    ("workload", "fields", "reason"),
    [
        (None, (), "workload_unavailable"),
        ("pilot-128", (), "workload_mismatch"),
        ("pilot-512", ("profiling_meta.workload_id",), "workload_redacted"),
        ("pilot-512", ("source",), "profiling_redacted"),
    ],
)
def test_profiling_policy_requires_matching_visible_workloads(
    tmp_path, monkeypatch, capsys, workload, fields, reason
):
    timings = {"private.span": _timing(5.0)}
    previous = _capture(tmp_path / "reference.json", timings, workload=workload, fields=fields)
    current = _capture(tmp_path / "candidate.json", timings)
    policy = tmp_path / "criteria.json"
    policy.write_text(json.dumps(_policy([_check("private.span")])), encoding="utf-8")

    for after, before in ((current, previous), (previous, current)):
        assert _evaluate(monkeypatch, after, before, policy) == 3
        captured = capsys.readouterr()
        assert json.loads(captured.out) == {
            "schema": "smonitor.profiling-policy-result@1",
            "status": "insufficient_evidence",
            "reason": reason,
            "checks": [],
        }


def test_profiling_policy_keeps_known_breaches_visible_with_other_spans_missing(
    tmp_path, monkeypatch, capsys
):
    previous = _capture(tmp_path / "reference.json", {"trajectory.rmsd": _timing(10.0)})
    current = _capture(tmp_path / "candidate.json", {"trajectory.rmsd": _timing(90.0)})
    policy = tmp_path / "criteria.json"
    policy.write_text(
        json.dumps(_policy([_check("trajectory.contacts"), _check()])), encoding="utf-8"
    )

    assert _evaluate(monkeypatch, current, previous, policy) == 1

    result = json.loads(capsys.readouterr().out)
    assert result["status"] == "outside_tolerance"
    assert [entry["status"] for entry in result["checks"]] == [
        "insufficient_evidence",
        "outside_tolerance",
    ]


@pytest.mark.parametrize(
    "policy_contents",
    [
        json.dumps(_policy([])),
        json.dumps(_policy([_check(), _check()])),
        json.dumps(_policy([{**_check(), "max_p95_increase_ms": float("nan")}])),
        json.dumps(_policy([{**_check(), "min_samples": True}])),
        json.dumps(_policy([{**_check(), "max_delta": 4.0}])),
        json.dumps({**_policy([_check()]), "workload_id": "/private/asset"}),
        '{"workload_id": "first", "workload_id": "second"}',
    ],
)
def test_profiling_policy_rejects_invalid_rules(tmp_path, monkeypatch, capsys, policy_contents):
    policy = tmp_path / "criteria.json"
    policy.write_text(policy_contents, encoding="utf-8")

    assert _evaluate(monkeypatch, tmp_path / "after.json", tmp_path / "before.json", policy) == 2

    captured = capsys.readouterr()
    assert not captured.out and "SMONITOR-BUNDLE-PROFILING-POLICY" in captured.err
    assert "/private/asset" not in captured.err


@pytest.mark.parametrize("resumed", [False, True])
def test_policy_does_not_treat_series_limited_evidence_as_a_tolerance_result(
    tmp_path, monkeypatch, capsys, resumed
):
    reference = _capture(
        tmp_path / "reference.json",
        {
            "trajectory.rmsd": _timing(10.0),
            "trajectory.contacts": _timing(10.0),
        },
    )
    timings = {"trajectory.rmsd": _timing(10.0)}
    if resumed:
        timings["trajectory.contacts"] = {**_timing(99.0), "series_limited": True}
    current = _capture(tmp_path / "current.json", timings)
    data = json.loads(current.read_bytes())
    data["report"]["profiling_omitted_records"] = 2
    current.write_text(json.dumps(data), encoding="utf-8")
    policy = tmp_path / "policy.json"
    policy.write_text(
        json.dumps(_policy([_check(), _check("trajectory.contacts")])), encoding="utf-8"
    )

    assert _evaluate(monkeypatch, current, reference, policy) == 3
    stable, limited = json.loads(capsys.readouterr().out)["checks"]
    assert stable["status"] == "within_tolerance"
    assert limited["reason"] == "profiling_series_limited"

    output = tmp_path / "output.html"
    args = [
        "render",
        current,
        "--previous",
        reference,
        "--profiling-policy",
        policy,
        "--out",
        output,
    ]
    monkeypatch.setattr(sys, "argv", ["smonitor", *map(str, args)])
    assert cli.main() == 0
    html = output.read_text(encoding="utf-8")
    assert "Omitted timing records" in html
    assert "Profiling series limit affected the evidence" in html


def test_profiling_policy_reports_invalid_bundle_separately(tmp_path, monkeypatch, capsys):
    invalid = tmp_path / "private-name.json"
    invalid.write_text("[]", encoding="utf-8")
    previous = _capture(tmp_path / "reference.json", {"trajectory.rmsd": _timing(10.0)})
    policy = tmp_path / "policy.json"
    policy.write_text(json.dumps(_policy([_check()])), encoding="utf-8")

    assert _evaluate(monkeypatch, invalid, previous, policy) == 2

    captured = capsys.readouterr()
    assert not captured.out and "SMONITOR-BUNDLE-PROFILING-INPUT" in captured.err
    assert "private-name" not in captured.err


@pytest.mark.parametrize("field", ["profiling_meta.workload_id", "profiling_meta"])
def test_rich_bundle_applies_requested_profiling_metadata_redaction(tmp_path, monkeypatch, field):
    manager = manager_module.Manager()
    monkeypatch.setattr(manager_module, "_manager_singleton", manager)
    manager.configure(handlers=[], profiling_hooks=[lambda: {"workload_id": "private-workload"}])

    visible = write_bundle(tmp_path / "visible.json")
    hidden = write_bundle(tmp_path / "hidden.json", redact_fields=[field])

    assert (
        json.loads(visible.read_text())["report"]["profiling_meta"]["workload_id"]
        == "private-workload"
    )
    assert "private-workload" not in hidden.read_text()


def test_html_comparison_and_offline_history_use_the_same_policy(tmp_path, monkeypatch, capsys):
    from smonitor._html_index import render_history

    reports = tmp_path / "reports"
    captures = {}
    for name, timing in {
        "reference": _timing(10.0),
        "repeat": _timing(14.0),
        "slow": _timing(15.0),
        "short": _timing(20.0, 12),
    }.items():
        run = reports / name
        run.mkdir(parents=True)
        captures[name] = _capture(run / "bundle.json", {"trajectory.rmsd": timing})
    policy = tmp_path / "criteria.json"
    policy.write_text(json.dumps(_policy([_check()])), encoding="utf-8")
    assert _evaluate(monkeypatch, captures["slow"], captures["reference"], policy) == 1
    result = json.loads(capsys.readouterr().out)

    output = tmp_path / "comparison.html"
    command = [
        "render",
        captures["slow"],
        "--previous",
        captures["reference"],
        "--out",
        output,
        "--profiling-policy",
        policy,
    ]
    monkeypatch.setattr(sys, "argv", ["smonitor", *map(str, command)])
    assert cli.main() == 0
    section = output.read_text().split('id="profiling-policy-title"', 1)[1]
    assert "Maximum increase (ms)" in section
    assert "<td>10.000</td><td>15.000</td><td>+5.000</td><td>4.0</td>" in section
    assert result["checks"][0]["delta_ms"] == 5

    folder = tmp_path / "html"
    command = [
        "history",
        reports,
        "--reference",
        "reference",
        "--out",
        folder,
        "--profiling-policy",
        policy,
    ]
    monkeypatch.setattr(sys, "argv", ["smonitor", *map(str, command)])
    assert cli.main() == 0
    page = (folder / "index.html").read_text()
    assert '<select id="run-policy">' in page
    for status in ("within_tolerance", "outside_tolerance", "insufficient_evidence"):
        assert page.count(f'data-policy-status="{status}"') == 1
    assert "pilot-512" not in page
    comparisons = [path.read_text() for path in folder.glob("compare-*.html")]
    assert any("Below the minimum sample count" in page for page in comparisons)

    _capture(captures["short"], {"trajectory.rmsd": _timing(20.0)}, fields=["source"])
    masked = render_history(
        reports, "reference", tmp_path / "redacted", profiling_policy_path=policy
    ).read_text()
    assert masked.count('data-policy-status="insufficient_evidence"') == 3
    assert "trajectory.rmsd" not in masked


@pytest.mark.parametrize("mode", ["render", "history", "live"])
def test_html_commands_report_invalid_policy_before_starting(tmp_path, monkeypatch, capsys, mode):
    run = tmp_path / "reference"
    run.mkdir()
    bundle = _capture(run / "bundle.json", {})
    output = tmp_path / "out"
    args = {
        "render": ["render", str(bundle), "--previous", str(bundle), "--out", str(output)],
        "history": ["history", str(tmp_path), "--reference", "reference", "--out", str(output)],
        "live": ["history", str(tmp_path), "--reference", "reference", "--serve"],
    }
    policy = tmp_path / "broken.json"
    policy.write_text("{}", encoding="utf-8")
    monkeypatch.setattr(sys, "argv", ["smonitor", *args[mode], "--profiling-policy", str(policy)])
    assert cli.main() == 2
    assert "SMONITOR-BUNDLE-PROFILING-POLICY" in capsys.readouterr().err
    assert not output.exists()
