from pathlib import Path

import smonitor
from smonitor.core.manager import get_manager


def test_config_precedence_runtime_over_env_and_file(tmp_path: Path, monkeypatch):
    cfg_file = tmp_path / "_smonitor.py"
    cfg_file.write_text('SMONITOR = {"level": "WARNING"}\n')
    monkeypatch.setenv("SMONITOR_LEVEL", "ERROR")
    smonitor.configure(config_path=tmp_path, level="INFO")
    manager = get_manager()
    assert manager.config.level == "INFO"


def test_config_precedence_env_over_file(tmp_path: Path, monkeypatch):
    cfg_file = tmp_path / "_smonitor.py"
    cfg_file.write_text('SMONITOR = {"level": "WARNING"}\n')
    monkeypatch.setenv("SMONITOR_LEVEL", "ERROR")
    smonitor.configure(config_path=tmp_path)
    manager = get_manager()
    assert manager.config.level == "ERROR"


def test_config_preserves_codes_when_new_config_has_none(tmp_path: Path):
    cfg_a = tmp_path / "a"
    cfg_b = tmp_path / "b"
    cfg_a.mkdir()
    cfg_b.mkdir()

    (cfg_a / "_smonitor.py").write_text(
        "CODES = {'X001': {'title': 'Test', 'user_message': 'A message'}}\n"
    )
    (cfg_b / "_smonitor.py").write_text("SMONITOR = {'level': 'WARNING'}\n")

    smonitor.configure(config_path=cfg_a)
    manager = get_manager()
    assert "X001" in manager.get_codes()

    smonitor.configure(config_path=cfg_b)
    manager = get_manager()
    assert "X001" in manager.get_codes()


def test_runtime_profile_selects_template_block_before_level_overrides(tmp_path, monkeypatch):
    from smonitor.handlers import MemoryHandler

    template = Path(smonitor.__file__).parent / "templates" / "_smonitor.py"
    config = tmp_path / "_smonitor.py"
    config.write_text(template.read_text(encoding="utf-8"), encoding="utf-8")
    monkeypatch.setenv("SMONITOR_PROFILE", "user")
    monkeypatch.delenv("SMONITOR_LEVEL", raising=False)
    sink = MemoryHandler()
    manager = smonitor.configure(config_path=tmp_path, profile="dev", handlers=[sink])
    assert (manager.config.profile, manager.config.level) == ("dev", "INFO")
    smonitor.emit("INFO", "visible")
    assert len(sink.events) == 1
    monkeypatch.setenv("SMONITOR_LEVEL", "ERROR")
    smonitor.configure(config_path=tmp_path, profile="qa")
    assert manager.config.level == "ERROR"
    smonitor.configure(config_path=tmp_path, profile="qa", level="DEBUG")
    assert manager.config.level == "DEBUG"
    manager.configure(config_path=config, profile="dev")
    assert manager.config.level == "INFO"


def test_standalone_profile_and_block_profile(tmp_path, monkeypatch):
    monkeypatch.delenv("SMONITOR_PROFILE", raising=False)
    monkeypatch.delenv("SMONITOR_LEVEL", raising=False)
    config = tmp_path / "_smonitor.py"
    config.write_text('PROFILE = "agent"\n')
    assert smonitor.configure(config_path=tmp_path).config.profile == "agent"
    config.write_text('SMONITOR = {"profile": "dev"}\nPROFILES = {"dev": {"level": "INFO"}}\n')
    manager = smonitor.configure(config_path=tmp_path)
    assert (manager.config.profile, manager.config.level) == ("dev", "INFO")
    monkeypatch.setenv("SMONITOR_PROFILE", "agent")
    assert smonitor.configure(config_path=tmp_path).config.profile == "agent"
