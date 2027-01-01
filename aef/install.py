"""Where this install is, as a path that other programs may keep in their settings."""

from __future__ import annotations

import sys
from pathlib import Path


def lasting(path: Path) -> Path:
    """Homebrew deletes `Cellar/NAME/VERSION` at every upgrade. Its `opt/NAME` always leads to the version in use."""
    parts = path.parts
    if "Cellar" in parts:
        at = parts.index("Cellar")
        linked = Path(*parts[:at], "opt", parts[at + 1], *parts[at + 3 :]) if len(parts) > at + 3 else path
        if linked.exists():
            return linked
    return path


def python() -> str:
    return str(lasting(Path(sys.executable)))
