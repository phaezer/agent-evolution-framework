"""Paths kept in other programs' settings must outlive a Homebrew upgrade."""

from __future__ import annotations

from pathlib import Path

import pytest

from aef import cli, install, slash
from aef.adapters.registry import ADAPTERS
from aef.service import Service

NAME = "agent-evolution-framework"


def brewed(root: Path, version: str) -> Path:
    """Install a version the way Homebrew does, in place of the one before. Returns its Python, by its own path."""
    python = root / "Cellar" / NAME / version / "libexec/bin/python"
    python.parent.mkdir(parents=True)
    python.touch()
    link = root / "opt" / NAME
    link.parent.mkdir(exist_ok=True)
    link.unlink(missing_ok=True)
    link.symlink_to(root / "Cellar" / NAME / version)
    return python


def test_a_homebrew_path_outlives_an_upgrade(tmp_path: Path) -> None:
    old = brewed(tmp_path, "0.1.1")
    kept = install.lasting(old)
    brewed(tmp_path, "0.1.2")
    old.unlink()
    assert kept.exists() and "0.1.1" not in str(kept)


def test_other_paths_stay_as_they_are(tmp_path: Path) -> None:
    unlinked = tmp_path / "Cellar" / NAME / "0.1.1" / "bin" / "aef"
    for path in (Path("/home/me/.venv/bin/python"), unlinked, tmp_path / "Cellar", tmp_path / "Cellar" / NAME):
        assert install.lasting(path) == path


def test_everything_that_is_kept_elsewhere_uses_it(service: Service, tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]) -> None:
    monkeypatch.setattr("aef.install.sys.executable", str(brewed(tmp_path / "brew", "0.1.1")))
    (tmp_path / "brew/Cellar" / NAME / "0.1.1/libexec/extensions/pi").mkdir(parents=True)
    monkeypatch.setattr(cli, "__file__", str(tmp_path / "brew/Cellar" / NAME / "0.1.1/libexec/cli.py"))
    monkeypatch.setattr("aef.slash.shutil.which", lambda _: None)

    cli.run(cli.parser().parse_args(["extension"]), service)
    assert f"/opt/{NAME}/libexec/extensions/pi" in capsys.readouterr().out
    assert f"/opt/{NAME}/libexec/bin/aef" in slash.add("claude-code").read_text()

    given: list[list[str]] = []
    monkeypatch.setattr(service.servers, "names", lambda host: {"words": 1} if host == "claude-code" else {})
    monkeypatch.setattr(ADAPTERS["claude-code"], "registered_servers", lambda *_: set())
    monkeypatch.setattr(ADAPTERS["claude-code"], "add_server", lambda _self, _name, command, _env: given.append(command))
    assert service.servers.sync() == []
    assert given[0][0] == str(tmp_path / "brew/opt" / NAME / "libexec/bin/python")
