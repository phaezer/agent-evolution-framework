from __future__ import annotations

import os
from collections.abc import Callable, Iterator
from pathlib import Path

import pytest

os.environ.setdefault("AEF_EMBEDDER", "lexical")  # Fast and offline. The recall test asks for the real model itself.

os.environ["AEF_BROWSER"] = ""  # Tests never open a browser.

from aef.demo import prepare, sample
from aef.service import Service

Make = Callable[..., Service]


@pytest.fixture(scope="session")
def admin() -> str:
    return Service().admin_dsn()


@pytest.fixture
def make(tmp_path: Path, admin: str, monkeypatch: pytest.MonkeyPatch) -> Iterator[Make]:
    for name in ("AEF_PI_SESSIONS", "AEF_CLAUDE_SESSIONS", "AEF_OPENCODE_DATA", "AEF_ADMIN_DSN"):
        monkeypatch.setenv(name, "")
    monkeypatch.setenv("AEF_COPILOT_CHAT_USER", str(tmp_path / "copilot-user"))
    # Approving a server tells Claude Code and OpenCode. Tests must never touch the real settings.
    monkeypatch.setenv("OPENCODE_CONFIG_DIR", str(tmp_path / "opencode"))
    monkeypatch.setenv("CLAUDE_CONFIG_DIR", str(tmp_path / "claude"))
    monkeypatch.setenv("AEF_CLAUDE_BIN", "false")
    cleaners = []

    def build(sessions: Callable[[Path], None] = sample, key: bool = True) -> Service:
        service, clean = prepare(tmp_path / f"run{len(cleaners)}", admin, sessions, key)
        cleaners.append(clean)
        return service

    yield build
    for clean in cleaners:
        clean()


@pytest.fixture
def service(make: Make) -> Service:
    return make()
