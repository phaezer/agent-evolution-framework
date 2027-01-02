"""Pi coding agent. Reads the JSONL v3 session files Pi writes."""

from __future__ import annotations

import json
import os
import subprocess
import tempfile
import time
from pathlib import Path
from typing import Any

from aef.adapters.base import amount, read_jsonl, read_skills, text_of, whole
from aef.core.evaluation.metrics import active_seconds
from aef.schemas import Event, Session


class PiAdapter:
    name = "pi"

    def __init__(self, root: Path | None = None) -> None:
        # pi-lens-ignore: jscpd:duplicate -- two hosts that happen to work alike, and each must be free to change
        self.root = root or Path(os.environ.get("AEF_PI_SESSIONS", "~/.pi/agent/sessions")).expanduser()

    def discover(self) -> list[Path]:
        return sorted(self.root.rglob("*.jsonl"))

    def skills(self) -> list[dict[str, str]]:
        return read_skills(Path("~/.pi/agent/skills").expanduser(), Path("~/.agents/skills").expanduser())

    def slash_file(self) -> Path | None:
        return None

    def run_task(self, container: str, prompt: str, skills: Path | None, model: str) -> dict[str, Any]:
        extension = Path(__file__).parents[1] / "extensions" / "trial" / "index.ts"
        args = ["pi", "-ne", "-ns", "-nc", "-np", "--no-session", "--mode", "json", "--tools", "read,bash,edit,write", "--model", model, "-e", str(extension)]
        if skills:
            args += ["--skill", str(skills)]
        env = {**os.environ, "AEF_TRIAL_CONTAINER": container, "AEF_TRIAL_SKILLS": str(skills or "")}
        began = time.monotonic()
        with tempfile.TemporaryDirectory(prefix="aef-task-") as empty:
            try:
                done = subprocess.run([*args, "-p", prompt], cwd=empty, env=env, stdin=subprocess.DEVNULL, capture_output=True, text=True, check=False, timeout=600)
            except subprocess.TimeoutExpired:
                return {"finished": False, "skill_read": False, "cost": 0.0, "note": "The agent did not finish in 10 minutes."}
        seconds = round(time.monotonic() - began, 1)
        cost, read, last = 0.0, False, {}
        tokens = tools = 0
        for line in done.stdout.splitlines():
            try:
                entry = json.loads(line)
            except ValueError:
                continue
            if entry.get("type") != "message_end" or (entry.get("message") or {}).get("role") != "assistant":
                continue
            last = entry["message"]
            usage = last.get("usage") or {}
            cost += amount((usage.get("cost") or {}).get("total"))
            tokens += sum(whole(usage.get(key)) for key in ("input", "cacheWrite", "output"))
            calls = [b for b in last.get("content") or [] if isinstance(b, dict) and b.get("type") == "toolCall"]
            tools += len(calls)
            read = read or any("SKILL.md" in json.dumps(b.get("arguments")) for b in calls)
        finished = done.returncode == 0 and last.get("stopReason") == "stop"
        return {"finished": finished, "skill_read": read, "cost": round(cost, 6), "seconds": seconds, "tokens": tokens, "calls": tools, "note": "" if finished else str(last.get("errorMessage") or done.stderr.strip()[-300:] or "The agent stopped early.")}

    def registered_servers(self, home: Path) -> set[str]:
        return set()  # The Pi extension asks `aef server names` at every start, so nothing is stored in Pi.

    def add_server(self, name: str, command: list[str], env: dict[str, str]) -> None:
        pass

    def remove_server(self, name: str) -> None:
        pass

    def parse(self, path: Path) -> Session | None:
        header: dict[str, Any] = {}
        events: list[Event] = []
        calls: dict[str, dict[str, Any]] = {}
        cost = 0.0
        tokens = {"input": 0, "output": 0, "cached": 0}
        stamps: list[str] = []
        for line, entry in read_jsonl(path):
            if entry.get("type") == "session":
                header = header or entry
                continue
            message = entry.get("message")
            if entry.get("type") != "message" or not isinstance(message, dict):
                continue
            stamps.append(str(entry.get("timestamp") or ""))
            role, content = message.get("role"), message.get("content")
            if role == "user":
                events.append(Event("user", line, text_of(content)))
            elif role == "assistant":
                for block in content if isinstance(content, list) else []:
                    if isinstance(block, dict) and block.get("type") == "toolCall":
                        calls[str(block.get("id"))] = block.get("arguments") or {}
                usage = message.get("usage") or {}
                cost += amount((usage.get("cost") or {}).get("total"))
                for name, keys in (("input", ("input", "cacheWrite")), ("output", ("output",)), ("cached", ("cacheRead",))):
                    tokens[name] += sum(whole(usage.get(key)) for key in keys)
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
                        whole(message.get("durationMs")),
                    )
                )
        if not header.get("id"):
            return None
        return Session("pi", str(header["id"]), str(header.get("timestamp", "")), str(header.get("cwd", "")), str(path), tuple(events), round(cost, 6), tokens, active_seconds(stamps))
