"""OpenCode. Reads the SQLite database OpenCode writes, and the JSON files older versions wrote."""

from __future__ import annotations

import json
import os
import sqlite3
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

from aef.adapters.base import amount, read_skills, save_settings, whole
from aef.core.evaluation.metrics import active_seconds
from aef.schemas import Event, Session

# The same marks OpenCode's own screen uses to show a tool call as refused rather than failed.
_STOPPED = ("rejected permission", "QuestionRejectedError", "specified a rule", "user dismissed", "Tool execution aborted")

Record = dict[str, Any]


def _stamp(ms: Any) -> str:
    try:
        return datetime.fromtimestamp(int(ms) / 1000, UTC).isoformat().replace("+00:00", "Z")
    except (TypeError, ValueError, OverflowError, OSError):
        return ""


def _load(file: Path) -> Record:
    try:
        data = json.loads(file.read_text(encoding="utf-8", errors="replace"))
    except (OSError, ValueError):
        return {}
    return data if isinstance(data, dict) else {}


def _config_dir() -> Path:
    if folder := os.environ.get("OPENCODE_CONFIG_DIR"):
        return Path(folder)
    return Path(os.environ.get("XDG_CONFIG_HOME") or "~/.config").expanduser() / "opencode"


class OpenCodeAdapter:
    name = "opencode"

    def __init__(self, root: Path | None = None) -> None:
        data = Path(os.environ.get("XDG_DATA_HOME") or "~/.local/share").expanduser() / "opencode"
        self.root = root or Path(os.environ.get("AEF_OPENCODE_DATA", str(data))).expanduser()

    # Finding sessions. A session in a database is named `<file>.db#<session id>`. An older session is its own JSON file.

    def _databases(self) -> list[Path]:
        return sorted(self.root.glob("opencode*.db"))

    def discover(self) -> list[Path]:
        found = sorted(self.root.glob("storage/session/*/*.json"))
        for db in self._databases():
            try:
                with self._open(db) as conn:
                    found += [Path(f"{db}#{row[0]}") for row in conn.execute("SELECT id FROM session ORDER BY time_created, id")]
            except sqlite3.Error:
                continue
        return found

    @staticmethod
    def _open(db: Path) -> sqlite3.Connection:
        # Read only, so a running OpenCode is never blocked or changed.
        return sqlite3.connect(f"{db.resolve().as_uri()}?mode=ro", uri=True, timeout=5)

    def parse(self, path: Path) -> Session | None:
        file, _, ident = str(path).partition("#")
        try:
            loaded = self._from_database(Path(file), ident) if ident else self._from_files(Path(file))
        except sqlite3.Error:
            return None
        if not loaded:
            return None
        info, messages = loaded
        return self._session(info, messages, str(path))

    def _from_database(self, db: Path, ident: str) -> tuple[Record, list[tuple[Record, list[Record]]]] | None:
        if not db.exists():
            return None
        with self._open(db) as conn:
            row = conn.execute("SELECT id, parent_id, directory, time_created FROM session WHERE id = ?", [ident]).fetchone()
            if not row:
                return None
            info = {"id": row[0], "parentID": row[1], "directory": row[2], "time": {"created": row[3]}}
            parent, root = row[1], row[0]
            while parent and (up := conn.execute("SELECT id, parent_id FROM session WHERE id = ?", [parent]).fetchone()):
                root, parent = up
            info["root"] = root
            parts: dict[str, list[Record]] = {}
            for part_id, message_id, data in conn.execute("SELECT id, message_id, data FROM part WHERE session_id = ? ORDER BY id", [ident]):
                if (part := self._json(data)) is not None:
                    parts.setdefault(message_id, []).append({**part, "id": part_id})
            messages = [
                ({**message, "id": message_id, "time": message.get("time") or {"created": created}}, parts.get(message_id, []))
                for message_id, created, data in conn.execute("SELECT id, time_created, data FROM message WHERE session_id = ? ORDER BY time_created, id", [ident])
                if (message := self._json(data)) is not None
            ]
        return info, messages

    @staticmethod
    def _json(text: str) -> Record | None:
        try:
            data = json.loads(text)
        except (TypeError, ValueError):
            return None
        return data if isinstance(data, dict) else None

    def _from_files(self, file: Path) -> tuple[Record, list[tuple[Record, list[Record]]]] | None:
        info = _load(file)
        if not info.get("id"):
            return None
        storage = file.parents[2]
        root, parent, seen = info["id"], info.get("parentID"), set()
        while parent and parent not in seen:
            seen.add(parent)
            above = next((_load(f) for f in storage.glob(f"session/*/{parent}.json")), {})
            if not above.get("id"):
                break
            root, parent = above["id"], above.get("parentID")
        info["root"] = root
        messages = [_load(f) for f in (storage / "message" / info["id"]).glob("*.json")]
        messages = sorted((m for m in messages if m.get("id")), key=lambda m: (whole((m.get("time") or {}).get("created")), str(m["id"])))
        return info, [(m, [p for f in sorted((storage / "part" / str(m["id"])).glob("*.json")) if (p := _load(f))]) for m in messages]

    # Turning messages into events

    def _session(self, info: Record, messages: list[tuple[Record, list[Record]]], path: str) -> Session:
        events: list[Event] = []
        tokens = {"input": 0, "output": 0, "cached": 0}
        cost = 0.0
        stamps: list[str] = []
        line = 0
        for message, parts in messages:
            line += 1
            stamps.append(_stamp((message.get("time") or {}).get("created")))
            if message.get("role") == "user":
                text = "\n".join(str(p.get("text") or "") for p in parts if p.get("type") == "text" and not p.get("synthetic"))
                if text:
                    events.append(Event("user", line, text))
                continue
            if message.get("role") != "assistant":
                continue
            used = message.get("tokens") or {}
            cache = used.get("cache") or {}
            tokens["input"] += whole(used.get("input")) + whole(cache.get("write"))
            tokens["output"] += whole(used.get("output")) + whole(used.get("reasoning"))
            tokens["cached"] += whole(cache.get("read"))
            cost += amount(message.get("cost"))
            for part in parts:
                line += 1
                if event := self._tool(part, line):
                    events.append(event)
            if error := message.get("error"):
                line += 1
                if isinstance(error, dict) and error.get("name") == "MessageAbortedError":
                    events.append(Event("stopped", line))
                else:
                    text = str(((error.get("data") or {}).get("message") if isinstance(error, dict) else error) or error)
                    events.append(Event("model_error", line, text, str(message.get("id") or line), "model", is_error=True))
        session_id = str(info.get("root") or info["id"])
        return Session("opencode", session_id, _stamp((info.get("time") or {}).get("created")), str(info.get("directory") or ""), path, tuple(events), round(cost, 6), tokens, active_seconds(stamps))

    @staticmethod
    def _tool(part: Record, line: int) -> Event | None:
        state = part.get("state")
        if part.get("type") != "tool" or not isinstance(state, dict) or state.get("status") not in ("completed", "error"):
            return None  # A call still running has no result yet.
        failed = state["status"] == "error"
        text = str(state.get("error") if failed else state.get("output") or "")
        if failed and any(mark in text for mark in _STOPPED):
            return Event("stopped", line)
        took = state.get("time") or {}
        ms = max(0, whole(took.get("end")) - whole(took.get("start"))) if took.get("end") else 0
        args = state.get("input")
        return Event("tool", line, text, str(part.get("callID") or part.get("id") or line), str(part.get("tool") or "unknown"), args if isinstance(args, dict) else {}, failed, ms)

    # Skills and servers

    def skills(self) -> list[dict[str, str]]:
        return read_skills(_config_dir() / "skills", Path("~/.claude/skills").expanduser(), Path("~/.agents/skills").expanduser())

    def slash_file(self) -> Path | None:
        return _config_dir() / "commands" / "aef.md"

    def run_task(self, container: str, prompt: str, skills: Path | None, model: str) -> dict[str, Any]:
        raise ValueError("Skills are tested with Pi. OpenCode has no way yet to run its tools in the test container.")

    # OpenCode merges config.json, opencode.json and opencode.jsonc from its config folder.
    # AEF writes only opencode.json, which is plain JSON, so comments in opencode.jsonc are never lost.

    def _settings(self) -> Path:
        return _config_dir() / "opencode.json"

    def registered_servers(self, home: Path) -> set[str]:
        servers = _load(self._settings()).get("mcp") or {}
        return {name for name, entry in servers.items() if name.startswith("aef-") and isinstance(entry, dict) and (entry.get("environment") or {}).get("AEF_HOME") == str(home)}

    def _write(self, change: Any) -> None:
        file = self._settings()
        settings: Record = _load(file) if file.exists() else {"$schema": "https://opencode.ai/config.json"}
        if not settings:
            raise RuntimeError(f"{file} is not a JSON object, so it was left alone")
        servers = settings.setdefault("mcp", {})
        if not isinstance(servers, dict):
            # pi-lens-ignore: jscpd:duplicate -- two hosts that happen to work alike, and each must be free to change
            # pi-lens-ignore: jscpd:duplicate -- two hosts that happen to work alike, and each must be free to change
            raise RuntimeError(f"mcp in {file} is not an object, so it was left alone")
        change(servers)
        save_settings(file, settings)

    def add_server(self, name: str, command: list[str], env: dict[str, str]) -> None:
        self._write(lambda servers: servers.__setitem__(name, {"type": "local", "command": command, "environment": env, "enabled": True}))

    def remove_server(self, name: str) -> None:
        self._write(lambda servers: servers.pop(name, None))
