"""The contract between a host runtime and the framework."""

from __future__ import annotations

import json
from collections.abc import Iterator
from pathlib import Path
from typing import Any, Protocol

from aef.schemas import Session


class RuntimeAdapter(Protocol):
    """Implement these to support another host. The core never imports an adapter."""

    name: str

    # pi-lens-ignore: no-ellipsis-body -- a protocol says what an adapter has, never how
    def discover(self) -> list[Path]:
        """Every session file this host has written."""
        ...

    # pi-lens-ignore: no-ellipsis-body -- a protocol says what an adapter has, never how
    def parse(self, path: Path) -> Session | None:
        """Read one file. Return None when it holds no session."""
        ...

    # pi-lens-ignore: no-ellipsis-body -- a protocol says what an adapter has, never how
    def skills(self) -> list[dict[str, str]]:
        """Skills installed for this host, as name, description and path."""
        ...

    # pi-lens-ignore: no-ellipsis-body -- a protocol says what an adapter has, never how
    def slash_file(self) -> Path | None:
        """Where this host looks for the text behind `/aef`. None when it gets the command in another way."""
        ...

    # pi-lens-ignore: no-ellipsis-body -- a protocol says what an adapter has, never how
    def run_task(self, container: str, prompt: str, skills: Path | None, model: str) -> dict[str, Any]:
        """Do one task with every tool call inside the container. Returns finished, skill_read, cost and note."""
        ...

    # pi-lens-ignore: no-ellipsis-body -- a protocol says what an adapter has, never how
    def registered_servers(self, home: Path) -> set[str]:
        """The aef-... servers in this host's own settings that belong to this data folder. Empty for a host that asks at every start."""
        ...

    # pi-lens-ignore: no-ellipsis-body -- a protocol says what an adapter has, never how
    def add_server(self, name: str, command: list[str], env: dict[str, str]) -> None:
        """Put one approved server in the host's settings."""
        ...

    # pi-lens-ignore: no-ellipsis-body -- a protocol says what an adapter has, never how
    def remove_server(self, name: str) -> None:
        """Take it out again."""
        ...


def whole(value: Any) -> int:
    """A count from a session file. What is missing or not a number counts as 0, so that one odd line never stops the reading."""
    try:
        return int(value or 0)
    except (TypeError, ValueError, OverflowError):
        return 0


def amount(value: Any) -> float:
    """The same for a cost."""
    try:
        return float(value or 0)
    except (TypeError, ValueError, OverflowError):
        return 0.0


def save_settings(file: Path, settings: dict[str, Any]) -> None:
    """Replace a host's settings in one rename, so that the host never reads half a file."""
    file.parent.mkdir(parents=True, exist_ok=True)
    spare = file.with_name(f".{file.name}.aef")
    # pi-lens-ignore: python-path-traversal -- a fixed name beside the host's own settings file
    spare.write_text(json.dumps(settings, indent=2) + "\n", encoding="utf-8")
    spare.replace(file)


def read_jsonl(path: Path) -> Iterator[tuple[int, dict[str, Any]]]:
    """Yield (line number, entry). A half-written last line is skipped, not fatal."""
    with path.open(encoding="utf-8", errors="replace") as handle:
        for number, line in enumerate(handle, 1):
            try:
                entry = json.loads(line)
            except ValueError:
                continue
            if isinstance(entry, dict):
                yield number, entry


def text_of(content: Any) -> str:
    if isinstance(content, str):
        return content
    if isinstance(content, list):
        return "\n".join(str(b.get("text", "")) for b in content if isinstance(b, dict) and b.get("type") == "text")
    return ""


def read_skills(*roots: Path) -> list[dict[str, str]]:
    found: dict[str, dict[str, str]] = {}
    for root in roots:
        for file in sorted(root.glob("*/SKILL.md")):
            fields: dict[str, str] = {}
            lines = file.read_text(encoding="utf-8", errors="replace").splitlines()
            if not lines or lines[0].strip() != "---":
                continue
            for line in lines[1:]:
                if line.strip() == "---":
                    break
                key, sep, value = line.partition(":")
                if sep and key in ("name", "description"):
                    fields[key] = value.strip().strip("\"'")
            name = fields.get("name") or file.parent.name
            found.setdefault(name, {"name": name, "description": fields.get("description", "")[:600], "path": str(file)})
    return list(found.values())
