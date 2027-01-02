"""GitHub Copilot Chat's local VS Code session store."""

from __future__ import annotations

import json
from pathlib import Path

import pytest

from aef.adapters.github_copilot_chat import GitHubCopilotChatAdapter


def request(text: str, timestamp: int) -> dict:
    return {"requestId": text, "timestamp": timestamp, "message": {"text": text}, "response": [], "promptTokens": 7, "completionTokens": 3}


def test_jsonl_sessions_replay_mutations_and_skip_legacy_copies(tmp_path: Path) -> None:
    folder = tmp_path / "workspaceStorage" / "workspace-1" / "chatSessions"
    folder.mkdir(parents=True)
    first = request("Try the command", 1767225600000)
    first["response"] = [
        {
            "kind": "toolInvocationSerialized",
            "toolCallId": "call-1",
            "toolId": "run_in_terminal",
            "isComplete": True,
            "startedAt": 1767225600000,
            "completedAt": 1767225600250,
            "toolSpecificData": {
                "commandLine": {"original": "missing-tool"},
                "output": {"text": "old output"},
                "state": {"exitCode": 127},
            },
        },
        {
            "kind": "toolInvocationSerialized",
            "toolCallId": "call-2",
            "toolId": "read_file",
            "isComplete": True,
            "resultError": {"code": "canceled", "message": "Canceled"},
        },
    ]
    second = request("Stop here", 1767225660000)
    second["modelState"] = {"value": "Cancelled"}
    state = {"sessionId": "chat-1", "creationDate": 1767225600000, "workingDirectory": "file:///workspace", "requests": [first]}
    log = folder / "chat-1.jsonl"
    log.write_text(
        "\n".join(
            (
                json.dumps({"kind": 0, "v": state}),
                json.dumps({"kind": 1, "k": ["requests", 0, "response", 0, "toolSpecificData", "output", "text"], "v": "zsh: command not found: missing-tool"}),
                json.dumps({"kind": 2, "k": ["requests"], "v": [second]}),
                '{"kind":',
            )
        ),
        encoding="utf-8",
    )
    (folder / "chat-1.json").write_text(json.dumps(state), encoding="utf-8")

    source = GitHubCopilotChatAdapter(tmp_path)
    assert source.discover() == [log]
    session = source.parse(log)
    assert session and session.task_id == "github-copilot-chat:chat-1"
    assert session.started_at == "2026-01-01T00:00:00Z" and session.cwd == "/workspace"
    assert [(event.kind, event.text) for event in session.events] == [
        ("user", "Try the command"),
        ("tool", "zsh: command not found: missing-tool"),
        ("stopped", ""),
        ("user", "Stop here"),
        ("stopped", ""),
    ]
    assert session.events[1].tool == "run_in_terminal" and session.events[1].args == {"command": "missing-tool"}
    assert session.events[1].call_id == "call-1" and session.events[1].ms == 250 and session.events[1].is_error
    assert session.tokens == {"input": 14, "output": 6, "cached": 0} and session.seconds == 60


def test_legacy_json_and_global_storage_sessions_are_discovered(tmp_path: Path) -> None:
    user = tmp_path / "User"
    legacy = user / "workspaceStorage" / "workspace-1" / "chatSessions"
    legacy.mkdir(parents=True)
    (legacy / "legacy.json").write_text(
        json.dumps(
            {
                "sessionId": "legacy",
                "creationDate": 1767225600000,
                "workingDirectory": "/workspace",
                "requests": [request("Hello", 1767225600000)],
            }
        ),
        encoding="utf-8",
    )
    global_sessions = user / "globalStorage" / "emptyWindowChatSessions"
    global_sessions.mkdir(parents=True)
    (global_sessions / "empty.json").write_text(
        json.dumps(
            {
                "sessionId": "empty",
                "creationDate": 1767225600000,
                "requests": [request("Quick chat", 1767225600000)],
            }
        ),
        encoding="utf-8",
    )

    source = GitHubCopilotChatAdapter(user)
    assert len(source.discover()) == 2
    session = source.parse(legacy / "legacy.json")
    assert session and session.events[0].text == "Hello"
    session = source.parse(global_sessions / "empty.json")
    assert session and session.task_id == "github-copilot-chat:empty"


def test_mcp_servers_preserve_other_copilot_configuration(tmp_path: Path, monkeypatch) -> None:
    monkeypatch.setenv("COPILOT_HOME", str(tmp_path / "copilot"))
    file = tmp_path / "copilot" / "mcp-config.json"
    other = {"type": "stdio", "command": "other", "args": [], "env": {"AEF_HOME": "/else"}}
    file.parent.mkdir()
    file.write_text(json.dumps({"custom": True, "mcpServers": {"aef-other": other}}), encoding="utf-8")
    source = GitHubCopilotChatAdapter(tmp_path)

    source.add_server("aef-words", ["python", "-m", "aef", "server", "run", "words"], {"AEF_HOME": "/home"})
    settings = json.loads(file.read_text())
    assert settings["custom"] is True
    assert settings["mcpServers"]["aef-words"] == {
        "type": "stdio",
        "command": "python",
        "args": ["-m", "aef", "server", "run", "words"],
        "env": {"AEF_HOME": "/home"},
        "tools": ["*"],
    }
    assert source.registered_servers(Path("/home")) == {"aef-words"}
    source.remove_server("aef-words")
    assert json.loads(file.read_text())["mcpServers"] == {"aef-other": other}


def test_invalid_copilot_mcp_config_is_not_overwritten(tmp_path: Path, monkeypatch) -> None:
    monkeypatch.setenv("COPILOT_HOME", str(tmp_path))
    file = tmp_path / "mcp-config.json"
    file.write_text("[]", encoding="utf-8")

    with pytest.raises(RuntimeError, match="is not a JSON object"):
        GitHubCopilotChatAdapter(tmp_path).add_server("aef-words", ["aef"], {})
    assert file.read_text(encoding="utf-8") == "[]"


def test_personal_copilot_skills_are_discovered(tmp_path: Path, monkeypatch) -> None:
    monkeypatch.setenv("COPILOT_HOME", str(tmp_path))
    skill = tmp_path / "skills" / "writing" / "SKILL.md"
    skill.parent.mkdir(parents=True)
    skill.write_text("---\nname: writing\ndescription: Draft prose\n---\n", encoding="utf-8")

    assert GitHubCopilotChatAdapter(tmp_path).skills() == [{"name": "writing", "description": "Draft prose", "path": str(skill)}]


def test_the_demo_leaves_real_chats_alone(make, tmp_path):
    chats = tmp_path / "copilot-user" / "globalStorage" / "emptyWindowChatSessions"  # Where the fixture says the real ones are.
    chats.mkdir(parents=True)
    chat = {"sessionId": "real", "creationDate": 1767225600000, "requests": [{"message": {"text": "A real question"}, "timestamp": 1767225600000}]}
    (chats / "real.json").write_text(json.dumps(chat))
    assert GitHubCopilotChatAdapter().parse(chats / "real.json")
    assert {s["host"] for s in make().overview()["sessions"]} == {"pi"}
