"""What a pip install must carry, and how the database container is started."""

import subprocess
import sys
from pathlib import Path

import pytest

from aef import container


def test_files_outside_python_are_in_the_package():
    shown = subprocess.run([sys.executable, "-m", "aef", "extension"], capture_output=True, text=True, check=True).stdout.strip()
    assert (Path(shown) / "aef.ts").exists() and (Path(shown) / "package.json").exists()
    assert container.COMPOSE.exists()


def test_up_keeps_an_existing_login(tmp_path, monkeypatch):
    calls = []
    monkeypatch.setattr(container, "_docker", lambda *args, **more: calls.append((args, more)) or args[0] != "volume")
    container.up(tmp_path)
    first = container.read_login(tmp_path)
    assert (tmp_path / "admin.env").stat().st_mode & 0o077 == 0
    container.up(tmp_path)
    assert container.read_login(tmp_path) == first == calls[-1][1]["login"]


def test_up_does_not_make_a_second_password_for_old_data(tmp_path, monkeypatch):
    monkeypatch.setattr(container, "_docker", lambda *args, **more: True)
    with pytest.raises(RuntimeError, match="aef_data volume exists"):
        container.up(tmp_path)
    assert not (tmp_path / "admin.env").exists()


def test_missing_docker_is_said_plainly(tmp_path, monkeypatch):
    monkeypatch.setenv("PATH", "")
    with pytest.raises(RuntimeError, match="Docker was not found"):
        container.up(tmp_path)
