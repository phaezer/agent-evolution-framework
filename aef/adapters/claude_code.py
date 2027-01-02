"""Claude Code. Reads the transcripts under ~/.claude/projects."""

from __future__ import annotations

import json
import os
import subprocess
from pathlib import Path
from typing import Any

from aef.adapters.base import read_jsonl, read_skills, text_of, whole
from aef.core.evaluation.metrics import active_seconds
from aef.schemas import Event, Session

_DENIED = ("The user doesn't want to proceed", "Request interrupted by user", "The user doesn't want to take this action")


class ClaudeCodeAdapter:
    name = "claude-code"

    def __init__(self, root: Path | None = None) -> None:
        # pi-lens-ignore: jscpd:duplicate -- two hosts that happen to work alike, and each must be free to change
        self.root = root or Path(os.environ.get("AEF_CLAUDE_SESSIONS", "~/.claude/projects")).expanduser()

    def discover(self) -> list[Path]:
        return sorted(self.root.rglob("*.jsonl"))

    def skills(self) -> list[dict[str, str]]:
        return read_skills(Path("~/.claude/skills").expanduser())

    def slash_file(self) -> Path | None:
        return Path(os.environ.get("CLAUDE_CONFIG_DIR") or "~/.claude").expanduser() / "skills" / "aef" / "SKILL.md"

    def run_task(self, container: str, prompt: str, skills: Path | None, model: str) -> dict[str, Any]:
        raise ValueError("Skills are tested with Pi. Claude Code has no way yet to run its tools in the test container.")

    def registered_servers(self, home: Path) -> set[str]:
        folder = os.environ.get("CLAUDE_CONFIG_DIR")
        file = Path(folder) / ".claude.json" if folder else Path("~/.claude.json").expanduser()
        if not file.exists():
            return set()
        # pi-lens-ignore: unchecked-throwing-call-python -- damaged settings must stop this, not pass for a host without servers
        servers = json.loads(file.read_text()).get("mcpServers") or {}
        return {name for name, entry in servers.items() if name.startswith("aef-") and (entry.get("env") or {}).get("AEF_HOME") == str(home)}

    def _claude(self, *args: str) -> None:
        # Claude Code writes its own settings file, so that a running session and this do not overwrite each other.
        try:
            done = subprocess.run([os.environ.get("AEF_CLAUDE_BIN", "claude"), "mcp", *args], stdin=subprocess.DEVNULL, capture_output=True, text=True, check=False, timeout=60)
        except FileNotFoundError:
            raise RuntimeError("the claude command was not found") from None
        if done.returncode:
            raise RuntimeError((done.stderr or done.stdout).strip()[-300:])

    def add_server(self, name: str, command: list[str], env: dict[str, str]) -> None:
        self._claude("add", "--scope", "user", name, *(f"--env={key}={value}" for key, value in env.items()), "--", *command)

    def remove_server(self, name: str) -> None:
        self._claude("remove", "--scope", "user", name)

    def parse(self, path: Path) -> Session | None:
        session_id = started = cwd = ""
        events: list[Event] = []
        calls: dict[str, dict[str, Any]] = {}
        usages: dict[str, dict[str, Any]] = {}  # One message spans several lines, each with the usage so far. The last one counts.
        stamps: list[str] = []
        for line, entry in read_jsonl(path):
            if entry.get("type") not in ("user", "assistant"):
                continue
            session_id = session_id or str(entry.get("sessionId") or "")
            started = started or str(entry.get("timestamp") or "")
            cwd = cwd or str(entry.get("cwd") or "")
            stamps.append(str(entry.get("timestamp") or ""))
            message = entry.get("message") or {}
            content = message.get("content")
            if entry["type"] == "assistant" and isinstance(message.get("usage"), dict):
                usages[str(message.get("id") or line)] = message["usage"]
            if entry.get("isApiErrorMessage"):
                events.append(Event("model_error", line, text_of(content), str(entry.get("uuid") or line), "model", is_error=True))
                continue
            if entry["type"] == "user" and isinstance(content, str) and not entry.get("isMeta"):
                events.append(Event("user", line, content))
            for block in content if isinstance(content, list) else []:
                if not isinstance(block, dict):
                    continue
                if block.get("type") == "tool_use":
                    calls[str(block.get("id"))] = block
                elif block.get("type") == "text" and entry["type"] == "user" and not entry.get("isMeta"):
                    events.append(Event("user", line, str(block.get("text", ""))))
                elif block.get("type") == "tool_result":
                    call_id = str(block.get("tool_use_id") or line)
                    call = calls.get(call_id, {})
                    text = text_of(block.get("content"))
                    if block.get("is_error") and any(mark in text for mark in _DENIED):
                        events.append(Event("stopped", line))
                        continue
                    args = call.get("input") or {}
                    events.append(Event("tool", line, text, call_id, str(call.get("name") or "unknown"), args if isinstance(args, dict) else {}, bool(block.get("is_error"))))
        if not session_id:
            return None
        tokens = {
            name: sum(whole(usage.get(key)) for usage in usages.values() for key in keys)
            for name, keys in (("input", ("input_tokens", "cache_creation_input_tokens")), ("output", ("output_tokens",)), ("cached", ("cache_read_input_tokens",)))
        }
        # Claude Code records no cost, so none is given.
        return Session("claude-code", session_id, started, cwd, str(path), tuple(events), 0.0, tokens, active_seconds(stamps))
