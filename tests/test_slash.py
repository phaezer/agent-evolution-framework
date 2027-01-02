"""`/aef` lands where each host looks for it, and never on top of a file of the user's own."""

from __future__ import annotations

import re
from pathlib import Path

import pytest
import yaml

from aef import cli, slash
from aef.adapters.registry import ADAPTERS
from aef.cli import parser
from aef.service import Service

PLACES = {"claude-code": "claude/skills/aef/SKILL.md", "opencode": "opencode/commands/aef.md", "github-copilot-chat": "copilot/skills/aef/SKILL.md"}


@pytest.fixture(autouse=True)
def folders(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Path:
    for name, folder in {"CLAUDE_CONFIG_DIR": "claude", "OPENCODE_CONFIG_DIR": "opencode", "COPILOT_HOME": "copilot"}.items():
        monkeypatch.setenv(name, str(tmp_path / folder))
    monkeypatch.setattr("aef.slash.shutil.which", lambda _: "/usr/bin/aef")
    return tmp_path


def aef(tmp_path: Path, *words: str) -> int:
    return cli.run(parser().parse_args(["slash", *words]), Service(tmp_path / "home"))


def test_every_host_but_pi_has_a_place() -> None:
    assert set(PLACES) == set(ADAPTERS) - {"pi"}


@pytest.mark.parametrize("host", PLACES)
def test_add_twice_then_remove(host: str, tmp_path: Path) -> None:
    for _ in range(2):
        assert aef(tmp_path, "add", host) == 0
        assert (tmp_path / PLACES[host]).read_text() == slash.SOURCE.read_text()
    assert slash.remove(host) is True
    assert not (tmp_path / PLACES[host]).exists()
    assert slash.remove(host) is False


@pytest.mark.parametrize("host", PLACES)
def test_a_file_of_the_users_own_is_left_alone(host: str, tmp_path: Path) -> None:
    own = tmp_path / PLACES[host]
    own.parent.mkdir(parents=True)
    own.write_text("mine")
    for action in (slash.add, slash.remove):
        with pytest.raises(ValueError, match="left alone"):
            action(host)
    assert own.read_text() == "mine"


def test_other_files_beside_it_stay(tmp_path: Path) -> None:
    other = slash.add("claude-code").with_name("notes.md")
    other.write_text("mine")
    slash.remove("claude-code")
    assert other.read_text() == "mine"


def test_the_program_is_named_in_full_when_not_on_path(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr("aef.slash.shutil.which", lambda _: None)
    assert "/bin/aef` wherever" in slash.add("claude-code").read_text()


def test_the_text_names_real_commands_and_only_the_user_starts_it() -> None:
    text = slash.SOURCE.read_text()
    head = yaml.safe_load(text.split("---")[1])
    assert head["name"] == "aef" and head["disable-model-invocation"] is True
    assert "$ARGUMENTS" in text and slash.MARK in text
    real = set(next(a for a in parser()._actions if a.dest == "command").choices or ())
    assert set(re.findall(r"`aef ([a-z]+)", text)) <= real


def test_nothing_that_decides_or_costs_money_is_allowed_beforehand() -> None:
    allowed = set(re.findall(r"Bash\(aef ([^)*]+?) \*\)", yaml.safe_load(slash.SOURCE.read_text().split("---")[1])["allowed-tools"]))
    assert allowed == {"ingest", "problems", "proposals", "show", "todo", "search", "report", "verify", "ui up", "ui down", "--help"}
