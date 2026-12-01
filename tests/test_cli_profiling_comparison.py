import json
import sys

import pytest

from smonitor import cli
from smonitor._sentinel_receive import receive_snapshot


def _bundle(path, timings, *, fields=()):
    content = {"report": {"timings": timings}, "redactions": {"redact_fields": list(fields)}}
    path.write_text(json.dumps(content), encoding="utf-8")
    return path


def _compare(monkeypatch, current, previous):
    monkeypatch.setattr(
        sys, "argv", ["smonitor", "compare", str(current), str(previous), "--profiling"]
    )
    return cli.main()


def test_profiling_json_and_html_use_the_same_saved_measurements(tmp_path, monkeypatch, capsys):
    previous = _bundle(
        tmp_path / "previous.json",
        {
            "trajectory.rmsd": {"p95_ms": 4.0, "sample_count": 24, "count": 30},
            "trajectory.removed": {"p95_ms": 5.0},
            "trajectory.small": {"p95_ms": 0.0, "sample_count": 4, "count": 4},
            "trajectory.unknown": {"p95_ms": 1.0, "sample_count": 2, "count": 1},
            "trajectory.invalid": {"p95_ms": float("nan")},
            "***": {"p95_ms": 100.0},
        },
    )
    current = _bundle(
        tmp_path / "current.json",
        {
            "trajectory.rmsd": {"p95_ms": 15.0, "sample_count": 24, "count": 24},
            "trajectory.small": {"p95_ms": 1.0, "sample_count": 4, "count": 4},
            "trajectory.unknown": {"p95_ms": 2.0, "sample_count": 1, "count": 1},
            "trajectory.invalid": {"p95_ms": float("inf")},
        },
    )

    assert _compare(monkeypatch, current, previous) == 0

    result = json.loads(capsys.readouterr().out)
    assert result["schema"] == "smonitor.profiling-comparison@1"
    assert result["status"] == "available"
    assert [entry["name"] for entry in result["entries"]] == [
        "trajectory.rmsd",
        "trajectory.unknown",
        "trajectory.small",
        "trajectory.removed",
    ]
    paired, unknown, small, unpaired = result["entries"]
    assert paired == {
        "name": "trajectory.rmsd",
        "previous": {"p95_ms": 4.0, "sample_count": 24, "count": 30},
        "current": {"p95_ms": 15.0, "sample_count": 24, "count": 24},
        "delta_ms": 11.0,
        "evidence": "sample_counts_reported",
    }
    assert unknown["previous"] == {"p95_ms": 1.0, "sample_count": None, "count": 1}
    assert unknown["evidence"] == "sample_counts_unavailable"
    assert small["previous"]["p95_ms"] == 0.0 and small["evidence"] == "limited_samples"
    assert unpaired["current"] == {"p95_ms": None, "sample_count": None, "count": None}
    assert unpaired["delta_ms"] is None and unpaired["evidence"] == "unpaired_p95"

    output = tmp_path / "comparison.html"
    monkeypatch.setattr(
        sys,
        "argv",
        ["smonitor", "render", str(current), "--previous", str(previous), "--out", str(output)],
    )
    assert cli.main() == 0
    assert (
        "<td>trajectory.rmsd</td><td>4.000</td><td>15.000</td><td>+11.000</td>"
        "<td>24 / 30</td><td>24 / 24</td><td>At least 20 samples per run</td>"
        in output.read_text(encoding="utf-8")
    )


@pytest.mark.parametrize("field", ["source", "human_summary.source"])
def test_profiling_json_applies_source_redaction_from_either_bundle(
    tmp_path, monkeypatch, capsys, field
):
    timing = {"private.span": {"p95_ms": 12.0}}
    hidden = _bundle(tmp_path / "hidden.json", timing, fields=[field])
    visible = _bundle(tmp_path / "visible.json", timing)

    for current, previous in ((visible, hidden), (hidden, visible)):
        assert _compare(monkeypatch, current, previous) == 0
        result = json.loads(capsys.readouterr().out)
        assert result == {
            "schema": "smonitor.profiling-comparison@1",
            "status": "redacted",
            "entries": [],
        }


def test_profiling_json_accepts_shared_snapshots_and_receipts(tmp_path, monkeypatch, capsys):
    timings = {"trajectory.fit": {"p95_ms": 4.0, "sample_count": 24, "count": 60}}
    shared = tmp_path / "snapshot.json"
    shared.write_text(
        json.dumps(
            {
                "schema": "smonitor.sentinel-snapshot@1",
                "report": {"timings": timings},
                "redactions": {"drop_extra": True, "drop_context": True, "redact_fields": []},
            }
        ),
        encoding="utf-8",
    )
    stored = receive_snapshot(shared, tmp_path / "received", run="pilot", revision=1)

    assert _compare(monkeypatch, shared, stored) == 0

    result = json.loads(capsys.readouterr().out)
    assert result["status"] == "available"
    assert result["entries"][0]["delta_ms"] == 0
    assert result["entries"][0]["current"]["count"] == 60


def test_profiling_json_reports_empty_timings_and_rejects_invalid_inputs(
    tmp_path, monkeypatch, capsys
):
    bundle = _bundle(tmp_path / "empty.json", {})
    assert _compare(monkeypatch, bundle, bundle) == 0
    assert json.loads(capsys.readouterr().out) == {
        "schema": "smonitor.profiling-comparison@1",
        "status": "no_timings",
        "entries": [],
    }

    invalid = tmp_path / "private-name.json"
    invalid.write_text('{"events": []}', encoding="utf-8")
    assert _compare(monkeypatch, invalid, bundle) == 2
    captured = capsys.readouterr()
    assert not captured.out
    assert "SMONITOR-BUNDLE-PROFILING-INPUT" in captured.err
    assert "private-name" not in captured.err
