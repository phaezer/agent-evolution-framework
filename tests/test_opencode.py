"""OpenCode: its database, its older JSON files, and its settings file."""

from __future__ import annotations

import json
import sqlite3
from pathlib import Path
from typing import Any

import pytest

from aef.adapters.opencode import OpenCodeAdapter
from aef.core.reflection import engine

USER = [{"type": "text", "text": "Convert it"}, {"type": "text", "text": "file contents", "synthetic": True}]
ASSISTANT = {"role": "assistant", "cost": 0.25, "tokens": {"input": 10, "output": 5, "reasoning": 2, "cache": {"write": 3, "read": 7}}}


def tool(call: str, command: str, status: str, text: str) -> dict[str, Any]:
    state = {"status": status, "input": {"command": command}, "time": {"start": 1000, "end": 1250}}
    state["error" if status == "error" else "output"] = text
    return {"type": "tool", "tool": "bash", "callID": call, "state": state}


PARTS = [
    {"type": "step-start"},
    tool("t1", "pandoc a.md", "error", "zsh: command not found: pandoc"),
    tool("t2", "rm x", "error", "Error: The user rejected permission to use this specific tool call."),
    tool("t3", "ls", "completed", "a.md"),
    tool("t4", "sleep 9", "running", ""),
]


def sessions_in_files(storage: Path) -> Path:
    """Write one session with a subagent, the way OpenCode up to 1.x did."""

    def put(relative: str, data: dict[str, Any]) -> None:
        (storage / relative).parent.mkdir(parents=True, exist_ok=True)
        (storage / relative).write_text(json.dumps(data))

    put("session/p1/ses_a.json", {"id": "ses_a", "directory": "/w", "time": {"created": 1767225600000}})
    put("session/p1/ses_b.json", {"id": "ses_b", "parentID": "ses_a", "directory": "/w", "time": {"created": 1767225601000}})
    put("message/ses_a/msg_1.json", {"id": "msg_1", "role": "user", "time": {"created": 1767225600000}})
    put("message/ses_a/msg_2.json", {"id": "msg_2", **ASSISTANT, "time": {"created": 1767225630000}})
    for number, part in enumerate(USER):
        put(f"part/msg_1/prt_{number}.json", part)
    for number, part in enumerate(PARTS):
        put(f"part/msg_2/prt_{number}.json", {"id": f"prt_{number}", **part})
    put("message/ses_b/msg_3.json", {"id": "msg_3", "role": "assistant", "time": {"created": 1767225640000}, "error": {"name": "ProviderAuthError", "data": {"message": "Not logged in"}}})
    return storage / "session" / "p1" / "ses_a.json"


def sessions_in_database(db: Path) -> None:
    """The same, the way OpenCode writes it now."""
    with sqlite3.connect(db) as conn:
        conn.executescript("""
            CREATE TABLE session (id text PRIMARY KEY, project_id text, parent_id text, slug text, directory text, title text, version text, time_created integer, time_updated integer);
            CREATE TABLE message (id text PRIMARY KEY, session_id text, time_created integer, time_updated integer, data text);
            CREATE TABLE part (id text PRIMARY KEY, message_id text, session_id text, time_created integer, time_updated integer, data text);
        """)
        conn.execute("INSERT INTO session VALUES ('ses_a', 'p1', NULL, 's', '/w', 't', '2.1.3', 1767225600000, 0)")
        conn.execute("INSERT INTO session VALUES ('ses_b', 'p1', 'ses_a', 's', '/w', 't', '2.1.3', 1767225601000, 0)")
        conn.execute("INSERT INTO message VALUES ('msg_1', 'ses_a', 1767225600000, 0, ?)", [json.dumps({"role": "user"})])
        conn.execute("INSERT INTO message VALUES ('msg_2', 'ses_a', 1767225630000, 0, ?)", [json.dumps(ASSISTANT)])
        conn.execute("INSERT INTO message VALUES ('msg_3', 'ses_b', 1767225640000, 0, ?)", [json.dumps({"role": "assistant", "error": {"name": "MessageAbortedError", "data": {"message": "aborted"}}})])
        for number, part in enumerate(USER):
            conn.execute("INSERT INTO part VALUES (?, 'msg_1', 'ses_a', 0, 0, ?)", [f"prt_0{number}", json.dumps(part)])
        for number, part in enumerate(PARTS):
            conn.execute("INSERT INTO part VALUES (?, 'msg_2', 'ses_a', 0, 0, ?)", [f"prt_1{number}", json.dumps(part)])
        conn.execute("INSERT INTO part VALUES ('prt_broken', 'msg_2', 'ses_a', 0, 0, '{half')")


def check(session: Any) -> None:
    assert session.task_id == "opencode:ses_a" and session.cwd == "/w" and session.started_at == "2026-01-01T00:00:00Z"
    assert [e.kind for e in session.events] == ["user", "tool", "stopped", "tool"]
    assert session.events[0].text == "Convert it"
    assert session.events[3].call_id == "t3" and session.events[3].ms == 250 and not session.events[3].is_error
    assert session.cost == 0.25 and session.tokens == {"input": 13, "output": 7, "cached": 7} and session.seconds == 30
    assert [e.signature for e in engine.collect(session)] == ["missing-command:pandoc"]


def test_sessions_in_json_files(tmp_path: Path) -> None:
    source = OpenCodeAdapter(tmp_path)
    check(source.parse(sessions_in_files(tmp_path / "storage")))
    child = source.parse(tmp_path / "storage" / "session" / "p1" / "ses_b.json")
    assert child and child.task_id == "opencode:ses_a"  # A subagent's work counts toward the session that started it.
    assert [(e.kind, e.text) for e in child.events] == [("model_error", "Not logged in")]
    assert len(source.discover()) == 2


def test_sessions_in_the_database(tmp_path: Path) -> None:
    sessions_in_database(tmp_path / "opencode.db")
    source = OpenCodeAdapter(tmp_path)
    found = source.discover()
    assert [str(f) for f in found] == [f"{tmp_path / 'opencode.db'}#ses_a", f"{tmp_path / 'opencode.db'}#ses_b"]
    check(source.parse(found[0]))
    child = source.parse(found[1])
    assert child and child.task_id == "opencode:ses_a" and [e.kind for e in child.events] == ["stopped"]
    assert source.parse(Path(f"{tmp_path / 'opencode.db'}#ses_none")) is None
    assert source.parse(Path(f"{tmp_path / 'gone.db'}#ses_a")) is None


def test_a_file_that_is_not_a_database_is_skipped(tmp_path: Path) -> None:
    (tmp_path / "opencode.db").write_text("not sqlite")
    source = OpenCodeAdapter(tmp_path)
    assert source.discover() == []
    assert source.parse(Path(f"{tmp_path / 'opencode.db'}#ses_a")) is None


def test_servers_go_in_opencode_json_and_nothing_else_changes(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("OPENCODE_CONFIG_DIR", str(tmp_path))
    (tmp_path / "opencode.jsonc").write_text('{ // mine\n "mcp": {} }')
    settings = tmp_path / "opencode.json"
    settings.write_text(json.dumps({"theme": "x", "mcp": {"aef-other": {"type": "local", "command": ["x"], "environment": {"AEF_HOME": "/else"}}}}))
    source = OpenCodeAdapter(tmp_path)
    source.add_server("aef-words", ["python", "-m", "aef"], {"AEF_HOME": "/home"})
    written = json.loads(settings.read_text())
    assert written["theme"] == "x" and written["mcp"]["aef-words"] == {"type": "local", "command": ["python", "-m", "aef"], "environment": {"AEF_HOME": "/home"}, "enabled": True}
    assert source.registered_servers(Path("/home")) == {"aef-words"}
    source.remove_server("aef-words")
    assert set(json.loads(settings.read_text())["mcp"]) == {"aef-other"}
    assert (tmp_path / "opencode.jsonc").read_text() == '{ // mine\n "mcp": {} }'
    settings.write_text("[]")
    with pytest.raises(RuntimeError):
        source.add_server("aef-words", ["x"], {})


def test_a_missing_settings_file_is_created(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("OPENCODE_CONFIG_DIR", str(tmp_path / "new"))
    source = OpenCodeAdapter(tmp_path)
    assert source.registered_servers(Path("/home")) == set()
    source.add_server("aef-words", ["x"], {"AEF_HOME": "/home"})
    assert source.registered_servers(Path("/home")) == {"aef-words"}
