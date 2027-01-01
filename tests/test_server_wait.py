"""Starting a server test waits for the result, so the agent does not have to ask again and again."""

from __future__ import annotations

import subprocess
import sys
import time
from typing import Any

import pytest

from aef import acquire
from aef.service import Service

CODE = "from mcp.server import MCPServer\nserver = MCPServer('words')\n"
CALLS = [{"tool": "count", "arguments": {}, "expect": "1"}]


@pytest.fixture
def draft(service: Service, monkeypatch: pytest.MonkeyPatch) -> Service:
    monkeypatch.setattr(acquire, "discover", lambda query: [])
    service.servers.discover("words")
    service.servers.create("words", CODE, CALLS, "The registry has nothing that fits.")
    return service


def stand_in(monkeypatch: pytest.MonkeyPatch, code: str) -> list[Any]:
    """Run `code` in place of the real test, which needs Docker."""
    real, started = subprocess.Popen, []

    def start(*_: Any, **options: Any) -> Any:
        started.append(real([sys.executable, "-c", code], **options))
        return started[-1]

    monkeypatch.setattr("aef.servers.subprocess.Popen", start)
    return started


def test_a_failure_comes_back_in_the_same_call(draft: Service, monkeypatch: pytest.MonkeyPatch) -> None:
    code = f"from pathlib import Path; from aef.service import Service; Service(Path({str(draft.home)!r})).servers.note_failure('words', 'It did not build')"
    started = stand_in(monkeypatch, code)
    answer = draft.servers.start_test("words", wait=30)
    assert answer["status"] == "failed" and answer["error"] == "It did not build"
    assert len(started) == 1


def test_a_test_that_dies_is_reported(draft: Service, monkeypatch: pytest.MonkeyPatch) -> None:
    stand_in(monkeypatch, "print('no docker here')")
    answer = draft.servers.start_test("words", wait=30)
    assert answer["status"] == "failed" and "no docker here" in answer["error"]


def test_a_slow_test_goes_on_and_is_not_started_twice(draft: Service, monkeypatch: pytest.MonkeyPatch) -> None:
    lock = str(draft.home / ".mcp.lock")
    started = stand_in(monkeypatch, f"import fcntl,time; f=open({lock!r},'w'); fcntl.flock(f,fcntl.LOCK_EX); time.sleep(20)")
    try:
        before = time.monotonic()
        assert draft.servers.start_test("words", wait=3)["status"] == "running"
        assert draft.servers.start_test("words", wait=1)["status"] == "running"
        assert time.monotonic() - before < 10
        assert len(started) == 1
    finally:
        started[0].kill()
        started[0].wait()


def test_refusals_say_what_to_do(draft: Service) -> None:
    with pytest.raises(ValueError, match="attached by itself"), draft.connect() as conn:
        draft._cited(conn, ["B-21cdf61abb45f9a9"])
    with pytest.raises(ValueError, match="1000 characters. It has 1001"):
        draft.servers.create("other", CODE, CALLS, "x" * 1001)
    draft.servers.create("other", CODE, CALLS, "x" * 1000)
