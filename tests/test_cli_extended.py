import json
import sys
from pathlib import Path

import pytest

import smonitor.cli as cli


def test_cli_validate_config_missing_file(monkeypatch, capsys):
    monkeypatch.setattr(sys, "argv", ["smonitor", "--validate-config"])
    rc = cli.main()
    out = capsys.readouterr().out
    assert rc == 1
    assert "No _smonitor.py found" in out


def test_cli_validate_config_invalid(tmp_path: Path, monkeypatch, capsys):
    (tmp_path / "_smonitor.py").write_text("SMONITOR = {'trace_depth': 'bad'}\n")
    monkeypatch.setattr(
        sys,
        "argv",
        ["smonitor", "--validate-config", "--config-path", str(tmp_path)],
    )
    rc = cli.main()
    out = capsys.readouterr().out
    assert rc == 2
    assert "Invalid _smonitor.py" in out


def test_cli_validate_config_success(tmp_path: Path, monkeypatch, capsys):
    (tmp_path / "_smonitor.py").write_text("SMONITOR = {}\n")
    monkeypatch.setattr(
        sys,
        "argv",
        ["smonitor", "--validate-config", "--config-path", str(tmp_path)],
    )
    rc = cli.main()
    out = capsys.readouterr().out
    assert rc == 0
    assert "SMONITOR" in out


def test_cli_export_invalid_config(tmp_path: Path, monkeypatch, capsys):
    (tmp_path / "_smonitor.py").write_text("SMONITOR = {'trace_depth': 'bad'}\n")
    monkeypatch.setattr(
        sys,
        "argv",
        ["smonitor", "export", "--config-path", str(tmp_path)],
    )
    rc = cli.main()
    out = capsys.readouterr().out
    assert rc == 2
    assert "Invalid _smonitor.py" in out


def test_cli_export_forwards_options(monkeypatch, capsys, tmp_path: Path):
    calls = {}

    def fake_write_bundle(out, **kwargs):
        calls["out"] = out
        calls["kwargs"] = kwargs
        return out

    monkeypatch.setattr(cli, "write_bundle", fake_write_bundle)
    monkeypatch.setattr(cli, "load_project_config", lambda *_: {"SMONITOR": {}})
    monkeypatch.setattr(cli, "validate_project_config", lambda *_: [])
    monkeypatch.setattr(cli.smonitor, "_configure_from_project_config", lambda *_, **__: None)

    out_path = tmp_path / "bundle.json"
    monkeypatch.setattr(
        sys,
        "argv",
        [
            "smonitor",
            "export",
            "--out",
            str(out_path),
            "--max-events",
            "10",
            "--since",
            "2026-01-01T00:00:00",
            "--drop-extra",
            "--drop-context",
            "--redact",
            "extra.password",
            "--append-events",
            "--force",
        ],
    )
    rc = cli.main()
    out = capsys.readouterr().out
    assert rc == 0
    assert str(out_path) in out
    assert calls["out"] == out_path
    assert calls["kwargs"]["project_config"] == {"SMONITOR": {}}
    assert calls["kwargs"]["max_events"] == 10
    assert calls["kwargs"]["since"] == "2026-01-01T00:00:00"
    assert calls["kwargs"]["drop_extra"] is True
    assert calls["kwargs"]["drop_context"] is True
    assert calls["kwargs"]["redact_fields"] == ["extra.password"]
    assert calls["kwargs"]["append_events"] is True
    assert calls["kwargs"]["force"] is True


def test_cli_atomic_export_requires_a_file_and_replaces_only_with_force(
    tmp_path, monkeypatch, capsys
):
    def export(path, *options):
        monkeypatch.setattr(
            sys, "argv", ["smonitor", "export", "--out", str(path), "--atomic", *options]
        )
        return cli.main()

    assert export(tmp_path / "directory") == 2
    assert "SMONITOR-BUNDLE-ATOMIC-INPUT" in capsys.readouterr().err
    path = tmp_path / "bundle.json"
    assert export(path) == 0
    before = path.read_bytes()
    assert export(path) == 2
    assert "SMONITOR-BUNDLE-ATOMIC-WRITE" in capsys.readouterr().err
    assert path.read_bytes() == before
    assert export(path, "--force") == 0
    assert isinstance(json.loads(path.read_bytes())["report"], dict)


def test_cli_compare_subcommand_json(monkeypatch, capsys):
    monkeypatch.setattr(
        sys,
        "argv",
        ["smonitor", "compare", "current.json", "previous.json"],
    )
    monkeypatch.setattr(
        cli,
        "compare_bundles",
        lambda current, previous: {"current_bundle": current, "previous_bundle": previous},
    )

    rc = cli.main()
    out = capsys.readouterr().out

    assert rc == 0
    assert '"current_bundle": "current.json"' in out


def test_cli_compare_subcommand_markdown(monkeypatch, capsys):
    monkeypatch.setattr(
        sys,
        "argv",
        ["smonitor", "compare", "current.json", "previous.json", "--format", "markdown"],
    )
    monkeypatch.setattr(cli, "compare_bundles", lambda current, previous: {"ok": True})
    monkeypatch.setattr(cli, "format_bundle_comparison_markdown", lambda diff: "# cmp")

    rc = cli.main()
    out = capsys.readouterr().out

    assert rc == 0
    assert "# cmp" in out


def test_cli_check_event_with_json_payload(tmp_path: Path, monkeypatch, capsys):
    (tmp_path / "_smonitor.py").write_text("SMONITOR = {}\n")
    emitted = {}

    def fake_emit(level, message, **kwargs):
        emitted["level"] = level
        emitted["message"] = message
        emitted["kwargs"] = kwargs
        return {}

    monkeypatch.setattr(cli.smonitor, "emit", fake_emit)
    monkeypatch.setattr(
        sys,
        "argv",
        [
            "smonitor",
            "--check",
            "--config-path",
            str(tmp_path),
            "--check-event",
            json.dumps(
                {
                    "level": "ERROR",
                    "message": "boom",
                    "source": "tests.x",
                    "code": "T-1",
                    "extra": {"hint": "do this"},
                    "category": "test",
                    "tags": ["ci"],
                }
            ),
        ],
    )
    rc = cli.main()
    out = capsys.readouterr().out
    assert rc == 0
    assert "OK" in out
    assert emitted["level"] == "ERROR"
    assert emitted["message"] == "boom"
    assert emitted["kwargs"]["source"] == "tests.x"
    assert emitted["kwargs"]["code"] == "T-1"


def test_cli_check_without_event_uses_defaults(tmp_path: Path, monkeypatch, capsys):
    (tmp_path / "_smonitor.py").write_text("SMONITOR = {}\n")
    emitted = {}

    def fake_emit(level, message, **kwargs):
        emitted["level"] = level
        emitted["message"] = message
        emitted["kwargs"] = kwargs
        return {}

    monkeypatch.setattr(cli.smonitor, "emit", fake_emit)
    monkeypatch.setattr(
        sys,
        "argv",
        [
            "smonitor",
            "--check",
            "--config-path",
            str(tmp_path),
            "--check-level",
            "WARNING",
            "--check-source",
            "tests.default",
            "--check-code",
            "C-1",
        ],
    )
    rc = cli.main()
    out = capsys.readouterr().out
    assert rc == 0
    assert "OK" in out
    assert emitted["level"] == "WARNING"
    assert emitted["message"] == "smonitor check event"
    assert emitted["kwargs"]["source"] == "tests.default"
    assert emitted["kwargs"]["code"] == "C-1"


def test_cli_check_invalid_config_returns_2(tmp_path: Path, monkeypatch, capsys):
    (tmp_path / "_smonitor.py").write_text("SMONITOR = {'trace_depth': 'bad'}\n")
    monkeypatch.setattr(
        sys,
        "argv",
        ["smonitor", "--check", "--config-path", str(tmp_path)],
    )
    rc = cli.main()
    out = capsys.readouterr().out
    assert rc == 2
    assert "Invalid _smonitor.py" in out


def test_cli_report_branch(monkeypatch, capsys):
    monkeypatch.setattr(sys, "argv", ["smonitor", "--report"])
    monkeypatch.setattr(cli.smonitor, "_configure_from_project_config", lambda *_, **__: None)
    monkeypatch.setattr(cli.smonitor, "report", lambda: {"calls_total": 1})
    rc = cli.main()
    out = capsys.readouterr().out
    assert rc == 0
    assert "calls_total" in out


def test_cli_main_without_report_returns_zero(monkeypatch):
    monkeypatch.setattr(sys, "argv", ["smonitor"])
    monkeypatch.setattr(cli.smonitor, "_configure_from_project_config", lambda *_, **__: None)
    rc = cli.main()
    assert rc == 0


def test_cli_check_event_invalid_json_raises(tmp_path: Path, monkeypatch):
    (tmp_path / "_smonitor.py").write_text("SMONITOR = {}\n")
    monkeypatch.setattr(
        sys,
        "argv",
        [
            "smonitor",
            "--check",
            "--config-path",
            str(tmp_path),
            "--check-event",
            "{not-json}",
        ],
    )
    with pytest.raises(json.JSONDecodeError):
        cli.main()


@pytest.mark.parametrize("action", ["validate-config", "check", "report", "export"])
def test_cli_uses_the_selected_project_configuration_once(tmp_path, monkeypatch, capsys, action):
    caller = tmp_path / "caller"
    caller.mkdir()
    (caller / "_smonitor.py").write_text("SMONITOR = {'level': 'ERROR'}\n", encoding="utf-8")
    selected = tmp_path / "selected"
    selected.mkdir()
    (selected / "_smonitor.py").write_text(
        "from pathlib import Path\n"
        "with Path(__file__).with_suffix('.loaded').open('a', encoding='utf-8') as loads:\n"
        "    loads.write('loaded\\n')\n"
        "SMONITOR = {'level': 'INFO', 'event_buffer_size': 7}\n"
        "CODES = {'SELECTED-I001': {'message': 'Selected project event'}}\n",
        encoding="utf-8",
    )
    monkeypatch.chdir(caller)
    for name in ("SMONITOR_LEVEL", "SMONITOR_PROFILE", "SMONITOR_ENABLED", "SMONITOR_EVENT_BUFFER"):
        monkeypatch.delenv(name, raising=False)

    destination = tmp_path / "bundle.json"
    command = ["export", "--out", str(destination)] if action == "export" else [f"--{action}"]
    command.extend(["--config-path", str(selected)])
    if action == "check":
        command.extend(
            ["--check-event", json.dumps({"level": "INFO", "message": "", "code": "SELECTED-I001"})]
        )
    monkeypatch.setattr(sys, "argv", ["smonitor", *command])

    assert cli.main() == 0
    output = capsys.readouterr().out
    if action == "validate-config":
        assert json.loads(output)["SMONITOR"]["level"] == "INFO"
    else:
        assert cli.smonitor.get_manager().config.level == "INFO"
        assert cli.smonitor.get_manager().config.event_buffer_size == 7
    if action == "check":
        (event,) = cli.smonitor.get_manager().recent_events()
        assert event["code"] == "SELECTED-I001"
        assert event["message"] == "Selected project event"
    if action == "export":
        payload = json.loads(destination.read_text(encoding="utf-8"))
        assert (
            payload["project_config"]["SMONITOR"]["level"] == payload["config"]["level"] == "INFO"
        )
    assert (selected / "_smonitor.loaded").read_text(encoding="utf-8") == "loaded\n"


def test_export_accepts_global_config_options_and_preserves_precedence(tmp_path, monkeypatch):
    (tmp_path / "_smonitor.py").write_text(
        "SMONITOR = {'level': 'INFO', 'trace_depth': 4, 'event_buffer_size': 7}\n",
        encoding="utf-8",
    )
    monkeypatch.setenv("SMONITOR_LEVEL", "ERROR")
    monkeypatch.setenv("SMONITOR_TRACE_DEPTH", "8")
    monkeypatch.delenv("SMONITOR_EVENT_BUFFER", raising=False)
    out = tmp_path / "bundle.json"
    monkeypatch.setattr(
        sys,
        "argv",
        [
            "smonitor",
            "--config-path",
            str(tmp_path),
            "--level",
            "WARNING",
            "export",
            "--out",
            str(out),
        ],
    )

    assert cli.main() == 0
    settings = json.loads(out.read_text(encoding="utf-8"))["config"]
    assert settings["level"] == "WARNING"
    assert settings["trace_depth"] == 8
    assert settings["event_buffer_size"] == 7
