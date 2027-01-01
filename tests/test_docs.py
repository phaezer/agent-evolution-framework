"""The documentation names what really exists, and leaves nothing out."""

from __future__ import annotations

import argparse
import re
from collections.abc import Iterator
from pathlib import Path

from aef.cli import parser
from aef.service import DEFAULT_CONFIG

ROOT = Path(__file__).parents[1]
DOCS = ROOT / "docs"
# Passed between AEF's own processes, not for users.
INTERNAL = {"AEF_CANDIDATES", "AEF_TRIAL_CONTAINER", "AEF_TRIAL_FOR_AGENT", "AEF_TRIAL_SKILLS"}


def commands(of: argparse.ArgumentParser, name: str = "aef") -> Iterator[str]:
    below = [a for a in of._actions if isinstance(a, argparse._SubParsersAction)]
    if not below:
        yield name
    for action in below:
        for word, child in action.choices.items():
            yield from commands(child, f"{name} {word}")


def column(page: str) -> set[str]:
    """The names in the first column of every table on a page."""
    return set(re.findall(r"^\| `(\w+)` \|", (DOCS / page).read_text(), re.M))


def test_every_command_is_listed_and_every_listed_one_exists() -> None:
    real = set(commands(parser()))
    first = [line.split(" | ")[0] for line in (DOCS / "commands.md").read_text().splitlines() if line.startswith("| `aef")]
    listed = {" ".join(re.split(r" [^a-z]", text)[0].split()) for cell in first for text in re.findall(r"`(aef[^`]*)`", cell)}
    assert {c for c in real if not any(f"{text} ".startswith(f"{c} ") for text in listed)} == set()
    assert {text for text in listed - {"aef"} if not any(f"{text} ".startswith(f"{c} ") for c in real)} == set()


def test_every_tool_is_listed() -> None:
    source = (ROOT / "aef/mcp/self_evolution/server.py").read_text()
    assert column("mcp-tools.md") == set(re.findall(r"@server\.tool\(\)\n(?:\s+@.*\n)*\s+def (\w+)", source))


def test_every_setting_and_variable_is_explained() -> None:
    code = "\n".join(p.read_text() for p in (ROOT / "aef").rglob("*") if p.suffix in (".py", ".ts"))
    read = set(re.findall(r"(?:environ(?:\.get\(|\[)\"|process\.env\.)(AEF_\w+|OTEL_\w+)", code))
    assert read >= {"AEF_HOME", "AEF_BIN"}
    assert read - INTERNAL <= column("configuration.md")
    assert set(DEFAULT_CONFIG) <= column("configuration.md")
