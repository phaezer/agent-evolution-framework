"""The review page opens by itself when the agent needs an approval."""

from __future__ import annotations

import asyncio
import socket
import subprocess
import sys
from pathlib import Path

import pytest
from mcp.server.mcpserver.exceptions import ToolError

from aef import page
from aef.mcp.self_evolution.server import build
from aef.service import Service


@pytest.fixture
def port() -> int:
    with socket.create_server(("127.0.0.1", 0)) as free:
        return free.getsockname()[1]


@pytest.fixture
def opened(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Path:
    """A stand-in browser that writes down each address."""
    log, program = tmp_path / "opened.txt", tmp_path / "browser"
    program.write_text(f'#!/bin/sh\necho "$1" >> "{log}"\n')
    program.chmod(0o755)
    monkeypatch.setenv("AEF_BROWSER", str(program))
    return log


def test_it_starts_the_page_once_and_opens_each_proposal(service: Service, port: int, opened: Path) -> None:
    try:
        assert "was opened" in page.show(service.home, "P-1", port)
        first = page.running(service.home, port)
        assert first
        assert "was opened" in page.show(service.home, "P-2", port)
        assert page.running(service.home, port) == first
        assert opened.read_text().split() == [f"http://localhost:{port}/#P-1", f"http://localhost:{port}/#P-2"]
        assert page.running(service.home / "other", port) is None
    finally:
        assert page.stop(service.home, port)
    assert page.running(service.home, port) is None


def test_another_program_on_the_port_is_never_opened(service: Service, opened: Path) -> None:
    other = subprocess.Popen([sys.executable, "-u", "-m", "http.server", "0", "--bind", "127.0.0.1"], stdout=subprocess.PIPE, stderr=subprocess.DEVNULL, text=True, cwd=service.home)
    try:
        assert other.stdout
        port = int(other.stdout.readline().split(" port ")[1].split()[0])
        assert "could not be opened" in page.show(service.home, "P-1", port)
        assert not opened.exists()
        assert not page.stop(service.home, port)
        assert other.poll() is None
    finally:
        other.kill()
        other.wait()


def test_without_a_desktop_it_only_says_where(service: Service, port: int, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.delenv("AEF_BROWSER")
    monkeypatch.setenv("SSH_CONNECTION", "1")
    assert "aef ui" in page.show(service.home, "P-1", port)
    assert page.running(service.home, port) is None


def test_a_filed_proposal_is_shown_and_a_refused_one_is_not(service: Service) -> None:
    shown: list[str] = []
    server = build(service, lambda proposal: shown.append(proposal) or "opened")
    signature = service.problems(recurring_only=True)[0]["signature"]
    answer = asyncio.run(server.call_tool("propose_improvement", {"signature": signature}))
    assert len(shown) == 1 and shown[0] in str(answer) and "opened" in str(answer)
    with pytest.raises(ToolError):
        asyncio.run(server.call_tool("propose_improvement", {"signature": "missing-command:nothing"}))
    assert len(shown) == 1
