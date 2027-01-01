"""Pi coding agent. Reads the JSONL v3 session files Pi writes."""

from __future__ import annotations

import os
from pathlib import Path
from typing import Any

from aef.adapters.base import read_jsonl, read_skills, text_of
from aef.schemas import Event, Session


class PiAdapter:
    name = "pi"

    def __init__(self, root: Path | None = None) -> None:
        self.root = root or Path(os.environ.get("AEF_PI_SESSIONS", "~/.pi/agent/sessions")).expanduser()

    def discover(self) -> list[Path]:
        return sorted(self.root.rglob("*.jsonl"))

    def skills(self) -> list[dict[str, str]]:
        return read_skills(Path("~/.pi/agent/skills").expanduser(), Path("~/.agents/skills").expanduser())

    def parse(self, path: Path) -> Session | None:
        header: dict[str, Any] = {}
        events: list[Event] = []
        calls: dict[str, dict[str, Any]] = {}
        cost = 0.0
        for line, entry in read_jsonl(path):
            if entry.get("type") == "session":
                header = header or entry
                continue
            message = entry.get("message")
            if entry.get("type") != "message" or not isinstance(message, dict):
                continue
            role, content = message.get("role"), message.get("content")
            if role == "user":
                events.append(Event("user", line, text_of(content)))
            elif role == "assistant":
                for block in content if isinstance(content, list) else []:
                    if isinstance(block, dict) and block.get("type") == "toolCall":
                        calls[str(block.get("id"))] = block.get("arguments") or {}
                cost += float(((message.get("usage") or {}).get("cost") or {}).get("total") or 0)
                if message.get("stopReason") == "error":
                    ident = str(entry.get("id") or line)
                    events.append(Event("model_error", line, str(message.get("errorMessage") or ""), ident, "model", is_error=True))
                elif message.get("stopReason") == "aborted":
                    events.append(Event("stopped", line))
            elif role == "toolResult":
                call_id = str(message.get("toolCallId") or entry.get("id") or line)
                args = calls.get(call_id, {})
                events.append(
                    Event(
                        "tool",
                        line,
                        text_of(content),
                        call_id,
                        str(message.get("toolName") or "unknown"),
                        args if isinstance(args, dict) else {},
                        bool(message.get("isError")),
                        int(message.get("durationMs") or 0),
                    )
                )
        if not header.get("id"):
            return None
        return Session("pi", str(header["id"]), str(header.get("timestamp", "")), str(header.get("cwd", "")), str(path), tuple(events), round(cost, 6))
