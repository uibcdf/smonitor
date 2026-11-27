import subprocess
import sys
from pathlib import Path

import pytest


@pytest.mark.parametrize(
    ("definition", "message"),
    [
        ("FOO = 1\n", "Unknown top-level key: FOO"),
        ('FILTERS = [{"rate_limit": "1/0"}]\n', "FILTERS[0].rate_limit"),
    ],
)
def test_cli_validate_config_strict(tmp_path: Path, definition: str, message: str):
    cfg = tmp_path / "_smonitor.py"
    cfg.write_text(definition)
    cmd = [
        sys.executable,
        "-m",
        "smonitor.cli",
        "--validate-config",
        "--config-path",
        str(tmp_path),
    ]
    out = subprocess.run(cmd, capture_output=True, text=True)
    assert out.returncode == 2
    assert "Invalid _smonitor.py" in out.stdout
    assert message in out.stdout
