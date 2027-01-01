"""Claude Code. Reads the transcripts under ~/.claude/projects."""

from __future__ import annotations

import os
from pathlib import Path
from typing import Any

from aef.adapters.base import read_jsonl, read_skills, text_of
from aef.schemas import Event, Session

_DENIED = ("The user doesn't want to proceed", "Request interrupted by user", "The user doesn't want to take this action")


class ClaudeCodeAdapter:
    name = "claude-code"

    def __init__(self, root: Path | None = None) -> None:
        self.root = root or Path(os.environ.get("AEF_CLAUDE_SESSIONS", "~/.claude/projects")).expanduser()

    def discover(self) -> list[Path]:
        return sorted(self.root.rglob("*.jsonl"))

    def skills(self) -> list[dict[str, str]]:
        return read_skills(Path("~/.claude/skills").expanduser())

    def run_task(self, container: str, prompt: str, skills: Path | None, model: str) -> dict[str, Any]:
        raise ValueError("Skills are tested with Pi. Claude Code has no way yet to run its tools in the test container.")

    def parse(self, path: Path) -> Session | None:
        session_id = started = cwd = ""
        events: list[Event] = []
        calls: dict[str, dict[str, Any]] = {}
        for line, entry in read_jsonl(path):
            if entry.get("type") not in ("user", "assistant"):
                continue
            session_id = session_id or str(entry.get("sessionId") or "")
            started = started or str(entry.get("timestamp") or "")
            cwd = cwd or str(entry.get("cwd") or "")
            content = (entry.get("message") or {}).get("content")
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
        return Session("claude-code", session_id, started, cwd, str(path), tuple(events))
