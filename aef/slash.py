"""Puts the `/aef` command into a host. The text is the same for all of them. Pi gets `/aef` from its extension instead."""

from __future__ import annotations

import shutil
from pathlib import Path

from aef import install
from aef.adapters.registry import adapter

SOURCE = Path(__file__).parent / "extensions" / "slash" / "SKILL.md"
MARK = "installed-by: aef"


def _place(host: str) -> Path:
    place = adapter(host).slash_file()
    if place is None:
        raise ValueError('Pi has /aef from the extension: pi install "$(aef extension)"')
    if place.is_symlink() or (place.exists() and MARK not in place.read_text(encoding="utf-8", errors="replace")):
        raise ValueError(f"{place} is not from AEF, so it was left alone. Move it away first.")
    return place


def add(host: str) -> Path:
    """Write or refresh the command. Returns the file."""
    place, text = _place(host), SOURCE.read_text(encoding="utf-8")
    if shutil.which("aef") is None:  # Installed in a virtual environment only: name the program in full.
        program = Path(install.python()).with_name("aef")
        text = text.replace("Run it with the `aef` command line program:", f"Run it with the `aef` command line program. It is not on PATH, so write `{program}` wherever `aef` stands below:")
    place.parent.mkdir(parents=True, exist_ok=True)
    # pi-lens-ignore: python-path-traversal -- the host's own fixed place for this command
    place.write_text(text, encoding="utf-8")
    return place


def remove(host: str) -> bool:
    place = _place(host)
    if not place.exists():
        return False
    place.unlink()
    if place.name == "SKILL.md" and not any(place.parent.iterdir()):
        place.parent.rmdir()
    return True
