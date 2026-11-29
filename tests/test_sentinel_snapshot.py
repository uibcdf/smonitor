import json
import sys

from smonitor import cli


def _rich_bundle(path, *, errors=2, redactions=()):
    data = {
        "generated_at": "2026-11-28T23:00:00.123456-06:00",
        "smonitor_version": "0.23.0+7.g0319f65",
        "python": {"version": "3.14.10", "implementation": "CPython"},
        "platform": {"system": "Linux", "release": "private-kernel-label", "machine": "x86_64"},
        "argv": ["/private/source.py", "private-command-option"],
        "runtime": {"run_id": "private-run-id"},
        "project_config": {"extra": {"token": "private-config-token"}},
        "providers": {"demo": {"package_root": "/private/provider-root"}},
        "report": {
            "warnings_total": 1,
            "errors_total": errors,
            "events_buffered": 1 + errors,
            "events_by_code": {"DEMO-E001": errors, "PRIVATE-W001": 1},
            "timings": {
                "trajectory.fit": {
                    "p95_ms": 4.0,
                    "sample_count": 1,
                    "count": 2,
                    "meta": "private-timing",
                },
                "private.fit": {"p95_ms": 8.0},
            },
        },
        "redactions": {"redact_fields": list(redactions)},
        "events": [{"code": "DEMO-E001", "source": "private-source", "message": "private-message"}],
    }
    path.write_text(json.dumps(data), encoding="utf-8")
    return path


def _command(monkeypatch, *args):
    monkeypatch.setattr(sys, "argv", ["smonitor", *map(str, args)])
    return cli.main()


def test_prepare_share_contains_only_explicit_snapshot_fields(tmp_path, monkeypatch):
    source = _rich_bundle(tmp_path / "rich.json")
    baseline = tmp_path / "default.json"
    assert _command(monkeypatch, "prepare-share", source, "--out", baseline) == 0
    compact = json.loads(baseline.read_text(encoding="utf-8"))
    assert set(compact) == {"schema", "generated_at", "report", "redactions"}
    assert compact["generated_at"] == "2026-11-29T05:00:00+00:00"
    assert compact["report"] == {"warnings_total": 1, "errors_total": 2, "events_buffered": 3}

    snapshot = tmp_path / "snapshot.json"
    assert (
        _command(
            monkeypatch,
            "prepare-share",
            source,
            "--out",
            snapshot,
            "--allow-code",
            "DEMO-E001",
            "--allow-code",
            "DEMO-ABSENT",
            "--allow-timing",
            "trajectory.fit",
            "--include-environment",
        )
        == 0
    )
    text = snapshot.read_text(encoding="utf-8")
    data = json.loads(text)
    assert data["schema"] == "smonitor.sentinel-snapshot@1"
    assert data["report"]["events_by_code"] == {"DEMO-E001": 2, "DEMO-ABSENT": 0}
    assert data["report"]["timings"] == {
        "trajectory.fit": {"p95_ms": 4.0, "sample_count": 1, "count": 2}
    }
    assert data["smonitor_version"] == "0.23.0" and data["development"] is True
    assert data["python"] == {"version": "3.14", "implementation": "CPython"}
    assert data["platform"] == {"system": "Linux", "machine": "x86_64"}
    assert "private" not in text and "PRIVATE-W001" not in text and "0319f65" not in text
    assert "events" not in data and "providers" not in data and "argv" not in data


def test_prepare_share_respects_code_and_source_masks(tmp_path, monkeypatch):
    source = _rich_bundle(
        tmp_path / "rich.json", redactions=("code", "human_summary.source", "extra.private-field")
    )
    snapshot = tmp_path / "snapshot.json"
    assert (
        _command(
            monkeypatch,
            "prepare-share",
            source,
            "--out",
            snapshot,
            "--allow-code",
            "DEMO-E001",
            "--allow-timing",
            "trajectory.fit",
        )
        == 0
    )
    text = snapshot.read_text(encoding="utf-8")
    assert "DEMO-E001" not in text and "trajectory.fit" not in text and "private" not in text
    assert json.loads(text)["redactions"]["redact_fields"] == ["code", "human_summary.source"]


def test_prepare_share_rejects_invalid_selection_without_overwrite(tmp_path, monkeypatch, capsys):
    source = _rich_bundle(tmp_path / "rich.json")
    snapshot = tmp_path / "snapshot.json"
    assert (
        _command(
            monkeypatch,
            "prepare-share",
            source,
            "--out",
            snapshot,
            "--allow-timing",
            "/private/file",
        )
        == 2
    )
    assert "SMONITOR-BUNDLE-SNAPSHOT-SELECTION" in capsys.readouterr().err
    assert not snapshot.exists()
    before = source.read_bytes()
    assert _command(monkeypatch, "prepare-share", source, "--out", source) == 2
    assert "SMONITOR-BUNDLE-RENDER-EXISTS" in capsys.readouterr().err
    assert source.read_bytes() == before


def test_shared_history_retains_zero_and_marks_unselected_counts(tmp_path, monkeypatch, capsys):
    before = _rich_bundle(tmp_path / "before.json", errors=0)
    after = _rich_bundle(tmp_path / "after.json")
    directory = tmp_path / "team"
    reference = directory / "reference" / "bundle.json"
    current = directory / "current" / "bundle.json"
    assert (
        _command(
            monkeypatch,
            "prepare-share",
            before,
            "--out",
            reference,
            "--allow-code",
            "DEMO-E001",
        )
        == 0
    )
    assert (
        _command(
            monkeypatch,
            "prepare-share",
            after,
            "--out",
            current,
            "--allow-code",
            "DEMO-E001",
            "--allow-code",
            "PRIVATE-W001",
            "--allow-timing",
            "trajectory.fit",
            "--include-environment",
        )
        == 0
    )
    sidecar = current.with_name("events.jsonl")
    sidecar.write_text("private-unapproved-sidecar", encoding="utf-8")
    comparison = tmp_path / "comparison.html"
    assert (
        _command(monkeypatch, "render", current, "--previous", reference, "--out", comparison) == 0
    )
    text = comparison.read_text(encoding="utf-8")
    assert "<td>0</td><td>2</td><td>+2</td>" in text
    assert "<td>&mdash;</td><td>1</td><td>&mdash;</td>" in text
    assert "trajectory.fit" in text and "0.23.0 (development)" in text

    index = tmp_path / "history"
    assert (
        _command(
            monkeypatch,
            "history",
            directory,
            "--reference",
            "reference",
            "--out",
            index,
            "--include-event-files",
        )
        == 0
    )
    page = (index / "index.html").read_text(encoding="utf-8")
    assert page.count('data-shared="true"') == 2
    assert "private-unapproved-sidecar" not in page

    assert _command(monkeypatch, "compare", current, reference) == 2
    assert "SMONITOR-BUNDLE-COMPARISON-INVALID" in capsys.readouterr().err
    assert (
        _command(
            monkeypatch,
            "render",
            current,
            "--events",
            sidecar,
            "--out",
            tmp_path / "unexpected.html",
        )
        == 2
    )
