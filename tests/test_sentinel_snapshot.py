import json
import os
import subprocess
import sys

import pytest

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


def _prepare(monkeypatch, path, *, errors=2):
    rich = _rich_bundle(path.with_suffix(".rich.json"), errors=errors)
    assert (
        _command(
            monkeypatch,
            "prepare-share",
            rich,
            "--out",
            path,
            "--allow-code",
            "DEMO-E001",
            "--allow-timing",
            "trajectory.fit",
            "--include-environment",
        )
        == 0
    )
    return path


def _receive(monkeypatch, source, directory, *, run="analysis", revision=1):
    return _command(
        monkeypatch,
        "receive",
        source,
        "--into",
        directory,
        "--run",
        run,
        "--revision",
        revision,
    )


def test_prepare_share_omits_timings_that_resumed_after_the_series_limit(tmp_path, monkeypatch):
    source = _rich_bundle(tmp_path / "rich.json")
    data = json.loads(source.read_bytes())
    data["report"]["timings"]["trajectory.fit"]["series_limited"] = True
    source.write_text(json.dumps(data), encoding="utf-8")
    snapshot = tmp_path / "snapshot.json"
    assert (
        _command(
            monkeypatch,
            "prepare-share",
            source,
            "--out",
            snapshot,
            "--allow-timing",
            "trajectory.fit",
        )
        == 0
    )
    assert "timings" not in json.loads(snapshot.read_bytes())["report"]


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


@pytest.mark.parametrize(
    ("environment", "expected"),
    [
        (
            {
                "smonitor_version": "0.24.0",
                "python": {"version": "3.14.10", "implementation": "LocalPython"},
            },
            {"smonitor_version": "0.24.0", "python": {"version": "3.14"}},
        ),
        ({"smonitor_version": "0.0.0+unknown", "python": {"version": "custom"}}, {}),
    ],
    ids=["public-version-and-coarse-python", "unknown-environment"],
)
def test_prepare_share_omits_unusable_environment_and_timings(
    tmp_path, monkeypatch, environment, expected
):
    source = _rich_bundle(tmp_path / "rich.json")
    bundle = json.loads(source.read_text(encoding="utf-8"))
    bundle.update(environment, platform={"system": "CustomOS", "machine": "worker-42"})
    bundle["report"]["timings"] = {
        "trajectory.valid": {"p95_ms": 4.0, "count": -1},
        "trajectory.unavailable": {"count": 4},
    }
    source.write_text(json.dumps(bundle), encoding="utf-8")
    destination = tmp_path / "snapshot.json"

    assert (
        _command(
            monkeypatch,
            "prepare-share",
            source,
            "--out",
            destination,
            "--include-environment",
            "--allow-timing",
            "trajectory.valid",
            "--allow-timing",
            "trajectory.unavailable",
        )
        == 0
    )

    snapshot = json.loads(destination.read_text(encoding="utf-8"))
    assert snapshot.pop("report")["timings"] == {"trajectory.valid": {"p95_ms": 4.0}}
    for field in ("schema", "generated_at", "redactions"):
        snapshot.pop(field)
    assert snapshot == expected


def test_prepare_share_requires_a_rich_bundle_report(tmp_path, monkeypatch, capsys):
    source = tmp_path / "unusable.json"
    source.write_text('{"report":null}', encoding="utf-8")
    destination = tmp_path / "snapshot.json"

    assert _command(monkeypatch, "prepare-share", source, "--out", destination) == 2
    assert "SMONITOR-BUNDLE-SNAPSHOT-INPUT" in capsys.readouterr().err
    assert not destination.exists()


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
    assert "<td>Previous</td><td>1</td><td>&mdash;</td><td>Selected code counts</td>" in text
    assert "<td>Current</td><td>3</td><td>&mdash;</td><td>Selected code counts</td>" in text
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
    assert page.count('data-version="0.23.0 (development)"') == 1
    assert page.count('data-environment="CPython 3.14 · Linux x86_64"') == 1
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


def test_shared_comparison_identifies_redacted_counts(tmp_path, monkeypatch):
    reference = _rich_bundle(tmp_path / "reference.json")
    source = _rich_bundle(tmp_path / "rich.json", redactions=("code",))
    shared = tmp_path / "shared.json"
    output = tmp_path / "comparison.html"
    assert (
        _command(monkeypatch, "prepare-share", source, "--out", shared, "--allow-code", "DEMO-E001")
        == 0
    )

    assert _command(monkeypatch, "render", shared, "--previous", reference, "--out", output) == 0

    page = output.read_text(encoding="utf-8")
    assert page.count("<td>Code counts redacted</td>") == 2
    assert "DEMO-E001" not in page and "PRIVATE-W001" not in page


def test_receive_keeps_one_run_and_rejects_stale_or_conflicting_revisions(
    tmp_path, monkeypatch, capsys
):
    first = _prepare(monkeypatch, tmp_path / "first.json", errors=0)
    update = _prepare(monkeypatch, tmp_path / "update.json")
    inbox = tmp_path / "team"
    destination = inbox / "run-analysis" / "bundle.json"
    assert _receive(monkeypatch, first, inbox) == 0
    first_stat = destination.stat()
    first.write_text(json.dumps(json.loads(first.read_text(encoding="utf-8"))), encoding="utf-8")
    assert _receive(monkeypatch, first, inbox) == 0
    assert (destination.stat().st_ino, destination.stat().st_mtime_ns) == (
        first_stat.st_ino,
        first_stat.st_mtime_ns,
    )
    assert _receive(monkeypatch, update, inbox, revision=2) == 0
    current = destination.read_bytes()
    assert json.loads(current)["revision"] == 2
    assert list(inbox.glob("*/bundle.json")) == [destination]
    for revision in (1, 2):
        assert _receive(monkeypatch, first, inbox, revision=revision) == 2
        assert "SMONITOR-BUNDLE-RECEIVE-REVISION" in capsys.readouterr().err
        assert destination.read_bytes() == current

    output = tmp_path / "report"
    assert (
        _command(monkeypatch, "history", inbox, "--reference", "run-analysis", "--out", output) == 0
    )
    report = (output / "run-1.html").read_text(encoding="utf-8")
    assert "Sentinel snapshot" in report and "DEMO-E001" in report
    assert "<dt>Errors</dt><dd>2</dd>" in report
    index = (output / "index.html").read_text(encoding="utf-8")
    assert 'data-version="0.23.0 (development)"' in index
    assert 'data-environment="CPython 3.14 · Linux x86_64"' in index


@pytest.mark.parametrize(
    "invalid", ["rich", "oversize", "unknown-field", "duplicate", "masked-code"]
)
def test_receive_rejects_invalid_payload_before_creating_a_history(
    tmp_path, monkeypatch, capsys, invalid
):
    source = _prepare(monkeypatch, tmp_path / "valid.json")
    raw = source.read_text(encoding="utf-8")
    if invalid == "rich":
        raw = source.with_suffix(".rich.json").read_text(encoding="utf-8")
    elif invalid == "oversize":
        raw += " " * 65536
    elif invalid == "duplicate":
        raw = raw.replace('"report": {', '"report": {}, "report": {', 1)
    else:
        payload = json.loads(raw)
        if invalid == "unknown-field":
            payload["report"]["timings"]["trajectory.fit"]["source"] = "/private/path"
        else:
            payload["redactions"]["redact_fields"] = ["code"]
        raw = json.dumps(payload)
    source.write_text(raw, encoding="utf-8")
    inbox = tmp_path / "inbox"
    assert _receive(monkeypatch, source, inbox) == 2
    error = capsys.readouterr().err
    assert "SMONITOR-BUNDLE-RECEIVE-INPUT" in error and "/private/path" not in error
    assert not inbox.exists()


@pytest.mark.parametrize(
    ("field", "value"),
    [
        ("smonitor_version", "0.24.0+1.g1234567"),
        ("development", False),
        ("python", {"version": "3.14.10"}),
        ("platform", {"system": "CustomOS"}),
        ("generated_at", "2026-11-28T23:00:00-06:00"),
        ("redactions", {"drop_extra": False, "drop_context": True, "redact_fields": []}),
        ("report", {"warnings_total": 2**53}),
        ("report", {"context": {"label": "local metadata"}}),
        ("report", {"timings": []}),
    ],
    ids=[
        "build-identifier",
        "development-marker",
        "python-patch",
        "unknown-platform",
        "non-utc-timestamp",
        "retained-extra",
        "unsafe-count",
        "additional-report-field",
        "invalid-timing-map",
    ],
)
def test_receive_rejects_snapshot_fields_outside_the_exchange_contract(
    tmp_path, monkeypatch, capsys, field, value
):
    source = _prepare(monkeypatch, tmp_path / "snapshot.json")
    payload = json.loads(source.read_text(encoding="utf-8"))
    payload[field] = value
    source.write_text(json.dumps(payload), encoding="utf-8")
    inbox = tmp_path / "inbox"

    assert _receive(monkeypatch, source, inbox) == 2
    assert "SMONITOR-BUNDLE-RECEIVE-INPUT" in capsys.readouterr().err
    assert not inbox.exists()


def test_receive_does_not_replace_a_mismatched_receipt_or_invalid_revision_floor(
    tmp_path, monkeypatch, capsys
):
    source = _prepare(monkeypatch, tmp_path / "snapshot.json")
    inbox = tmp_path / "inbox"
    assert _receive(monkeypatch, source, inbox, run="analysis") == 0
    receipt = inbox / "run-analysis" / "bundle.json"
    stored = json.loads(receipt.read_text(encoding="utf-8"))
    stored["run"] = "different-analysis"
    receipt.write_text(json.dumps(stored), encoding="utf-8")
    before = receipt.read_bytes()

    assert _receive(monkeypatch, source, inbox, run="analysis", revision=2) == 2
    assert "SMONITOR-BUNDLE-RECEIVE-STORAGE" in capsys.readouterr().err
    assert receipt.read_bytes() == before

    folder = inbox / "run-retired"
    folder.mkdir()
    revision_floor = folder / ".retired-revision"
    revision_floor.write_text("0", encoding="utf-8")
    assert _receive(monkeypatch, source, inbox, run="retired", revision=2) == 2
    assert "SMONITOR-BUNDLE-RECEIVE-STORAGE" in capsys.readouterr().err
    assert revision_floor.read_text(encoding="utf-8") == "0"
    assert not (folder / "bundle.json").exists()


def test_receive_serializes_writers_and_preserves_a_receipt_after_write_error(
    tmp_path, monkeypatch, capsys
):
    from smonitor import _sentinel_receive

    source = _prepare(monkeypatch, tmp_path / "snapshot.json")
    inbox = tmp_path / "team"
    assert _receive(monkeypatch, source, inbox, run="../outside") == 2
    assert "SMONITOR-BUNDLE-RECEIVE-KEY" in capsys.readouterr().err and not inbox.exists()
    assert _receive(monkeypatch, source, inbox) == 0
    folder = inbox / "run-analysis"
    destination = folder / "bundle.json"
    before = destination.read_bytes()
    with _sentinel_receive._run_lock(folder / ".receive-lock"):
        blocked = subprocess.run(
            [
                sys.executable,
                "-m",
                "smonitor.cli",
                "receive",
                str(source),
                "--into",
                str(inbox),
                "--run",
                "analysis",
                "--revision",
                "2",
            ],
            capture_output=True,
            text=True,
            timeout=10,
        )
    assert blocked.returncode == 2 and "SMONITOR-BUNDLE-RECEIVE-BUSY" in blocked.stderr

    def interrupt(_):
        raise OSError("simulated write failure")

    with monkeypatch.context() as context:
        context.setattr(_sentinel_receive.os, "fsync", interrupt)
        assert _receive(monkeypatch, source, inbox, revision=2) == 2
    assert "SMONITOR-BUNDLE-RECEIVE-STORAGE" in capsys.readouterr().err
    assert destination.read_bytes() == before and not list(folder.glob(".incoming-*"))
    assert _receive(monkeypatch, source, inbox, revision=2) == 0
    assert json.loads(destination.read_text(encoding="utf-8"))["revision"] == 2


def test_prune_plans_then_removes_expired_receipts_and_preserves_the_revision_floor(
    tmp_path, monkeypatch, capsys
):
    from smonitor import _sentinel_receive

    source = _prepare(monkeypatch, tmp_path / "snapshot.json")
    inbox = tmp_path / "runs"
    assert _receive(monkeypatch, source, inbox, run="old", revision=2) == 0
    assert _receive(monkeypatch, source, inbox, run="fresh") == 0
    capsys.readouterr()
    old = inbox / "run-old" / "bundle.json"
    recent = inbox / "run-fresh" / "bundle.json"
    stamp = old.stat().st_mtime_ns - 2 * _sentinel_receive._DAY_NS
    os.utime(old, ns=(stamp, stamp))
    saved = old.read_bytes()
    assert _command(monkeypatch, "prune", inbox, "--older-than-days", 1) == 0
    plan = json.loads(capsys.readouterr().out)
    assert plan == {
        "eligible": [{"run": "old", "revision": 2, "bytes": len(saved)}],
        "removed": [],
        "skipped": [],
    }
    assert old.read_bytes() == saved and not (old.parent / ".retired-revision").exists()
    with _sentinel_receive._run_lock(old.parent / ".receive-lock"):
        blocked = subprocess.run(
            [
                sys.executable,
                "-m",
                "smonitor.cli",
                "prune",
                str(inbox),
                "--older-than-days",
                "1",
                "--apply",
            ],
            capture_output=True,
            text=True,
            timeout=10,
        )
        assert blocked.returncode == 2
        assert json.loads(blocked.stdout)["skipped"] == [
            {"run": "old", "reason": "SMONITOR-BUNDLE-RECEIVE-BUSY"}
        ]
    assert _command(monkeypatch, "prune", inbox, "--older-than-days", 1, "--apply") == 0
    assert json.loads(capsys.readouterr().out)["removed"] == plan["eligible"]
    assert not old.exists() and recent.is_file()
    assert _receive(monkeypatch, source, inbox, run="old", revision=2) == 2
    assert "SMONITOR-BUNDLE-RECEIVE-REVISION" in capsys.readouterr().err and not old.exists()
    assert _receive(monkeypatch, source, inbox, run="old", revision=3) == 0
    assert json.loads(old.read_text())["revision"] == 3
