"""GitHub Copilot Chat in VS Code. Reads VS Code's local chat-session store."""

from __future__ import annotations

import json
import os
import sys
from datetime import UTC, datetime
from pathlib import Path
from typing import Any
from urllib.parse import unquote, urlparse

from aef.adapters.base import read_skills, save_settings, whole
from aef.core.evaluation.metrics import active_seconds
from aef.schemas import Event, Session


def _user_dirs() -> list[Path]:
    if folder := os.environ.get("AEF_COPILOT_CHAT_USER"):
        return [Path(folder).expanduser()]
    if sys.platform == "darwin":
        base = Path("~/Library/Application Support").expanduser()
    elif os.name == "nt":
        base = Path(os.environ.get("APPDATA") or Path.home() / "AppData" / "Roaming")
    else:
        base = Path(os.environ.get("XDG_CONFIG_HOME") or "~/.config").expanduser()
    return [base / product / "User" for product in ("Code", "Code - Insiders")]


def _config_file() -> Path:
    return Path(os.environ.get("COPILOT_HOME") or "~/.copilot").expanduser() / "mcp-config.json"


def _stamp(value: Any) -> str:
    if isinstance(value, str):
        return value
    try:
        return datetime.fromtimestamp(int(value) / 1000, UTC).isoformat().replace("+00:00", "Z")
    except (TypeError, ValueError, OverflowError, OSError):
        return ""


def _at(root: Any, path: list[Any]) -> Any:
    value = root
    for part in path:
        if isinstance(value, dict) and isinstance(part, str):
            value = value.get(part)
        elif isinstance(value, list) and type(part) is int and 0 <= part < len(value):
            value = value[part]
        else:
            return None
    return value


def _apply(root: dict[str, Any], entry: dict[str, Any]) -> bool:
    kind, path = entry.get("kind"), entry.get("k")
    if kind == 0:
        return isinstance(entry.get("v"), dict)
    if not isinstance(path, list) or not path:
        return False
    if kind == 2:
        target = _at(root, path)
        if not isinstance(target, list):
            return False
        index = entry.get("i")
        if index is not None:
            if type(index) is not int or not 0 <= index <= len(target):
                return False
            del target[index:]
        values = entry.get("v", [])
        if not isinstance(values, list):
            return False
        target.extend(values)
        return True
    if kind not in (1, 3):
        return False
    parent, key = _at(root, path[:-1]), path[-1]
    if isinstance(parent, dict) and isinstance(key, str):
        if kind == 1:
            parent[key] = entry.get("v")
        else:
            parent.pop(key, None)
        return True
    if isinstance(parent, list) and type(key) is int and 0 <= key < len(parent):
        parent[key] = entry.get("v") if kind == 1 else None
        return True
    return False


def _load(path: Path) -> dict[str, Any] | None:
    if path.suffix == ".json":
        try:
            value = json.loads(path.read_text(encoding="utf-8", errors="replace"))
        except (OSError, ValueError):
            return None
        return value if isinstance(value, dict) else None

    state: dict[str, Any] | None = None
    try:
        with path.open(encoding="utf-8", errors="replace") as stream:
            for line in stream:
                try:
                    entry = json.loads(line)
                except ValueError:
                    continue
                if not isinstance(entry, dict):
                    continue
                if entry.get("kind") == 0:
                    value = entry.get("v")
                    state = value if isinstance(value, dict) else None
                elif state is not None:
                    _apply(state, entry)
    except OSError:
        return None
    return state


def _cwd(value: Any) -> str:
    if not isinstance(value, str):
        return ""
    uri = urlparse(value)
    if uri.scheme != "file":
        return value
    path = unquote(uri.path)
    return f"//{uri.netloc}{path}" if uri.netloc and uri.netloc != "localhost" else path


def _error_text(value: Any) -> str:
    if isinstance(value, dict):
        return str(value.get("message") or value.get("detail") or value.get("code") or "")
    return str(value or "")


def _tool(part: dict[str, Any], line: int) -> Event | None:
    if part.get("kind") != "toolInvocationSerialized" or not part.get("isComplete"):
        return None
    details = part.get("toolSpecificData")
    details = details if isinstance(details, dict) else {}
    command = details.get("commandLine")
    command = command.get("original") if isinstance(command, dict) else None
    args = {"command": command} if isinstance(command, str) else {}
    inputs = details.get("input")
    if isinstance(inputs, dict):
        args.update(inputs)
    elif isinstance(inputs, str) and inputs:
        try:
            parsed = json.loads(inputs)
        except ValueError:
            parsed = None
        args.update(parsed if isinstance(parsed, dict) else {"input": inputs})
    output = details.get("output")
    if isinstance(output, dict):
        output = output.get("text")
    result_error = part.get("resultError")
    error = _error_text(result_error)
    error_code = str(result_error.get("code") or "").lower() if isinstance(result_error, dict) else ""
    state = details.get("state")
    exit_code = state.get("exitCode") if isinstance(state, dict) else None
    failed = result_error is not None or isinstance(exit_code, int) and exit_code != 0
    text = str(output or error or "")
    lowered = error.lower()
    if failed and (error_code in ("canceled", "cancelled", "rejected") or any(term in lowered for term in ("user declined", "rejected by user", "user rejected", "canceled by user"))):
        return Event("stopped", line)
    started, completed = part.get("startedAt"), part.get("completedAt")
    # pi-lens-ignore: unchecked-numeric-parse-python -- both are checked to be numbers on the same line
    elapsed = max(0, int(completed) - int(started)) if isinstance(started, (int, float)) and isinstance(completed, (int, float)) else 0
    return Event("tool", line, text, str(part.get("toolCallId") or line), str(part.get("toolId") or "unknown"), args, failed, elapsed)


class GitHubCopilotChatAdapter:
    name = "github-copilot-chat"

    def __init__(self, root: Path | None = None) -> None:
        roots = [root] if root else _user_dirs()
        self.roots = [folder for base in roots for folder in (base, *(profile for profile in (base / "profiles").glob("*") if profile.is_dir()))]

    def discover(self) -> list[Path]:
        candidates: set[Path] = set()
        for user in self.roots:
            workspace = user / "workspaceStorage"
            for folder in workspace.glob("*/chatSessions"):
                candidates.update(folder.glob("*.json"))
                candidates.update(folder.glob("*.jsonl"))
            legacy = workspace / "no-workspace" / "chatSessions"
            candidates.update(legacy.glob("*.json"))
            candidates.update(legacy.glob("*.jsonl"))
            for folder in (user / "globalStorage" / "emptyWindowChatSessions", user / "globalStorage" / "transferredChatSessions"):
                candidates.update(folder.glob("*.json"))
                candidates.update(folder.glob("*.jsonl"))
        logs = {path for path in candidates if path.suffix == ".jsonl"}
        return sorted(logs | {path for path in candidates if path.suffix == ".json" and path.with_suffix(".jsonl") not in logs})

    def skills(self) -> list[dict[str, str]]:
        copilot_home = Path(os.environ.get("COPILOT_HOME") or "~/.copilot").expanduser()
        return read_skills(copilot_home / "skills")

    def slash_file(self) -> Path | None:
        return _config_file().parent / "skills" / "aef" / "SKILL.md"

    def run_task(self, container: str, prompt: str, skills: Path | None, model: str) -> dict[str, Any]:
        raise ValueError("Skills are tested with Pi. GitHub Copilot Chat has no way yet to run its tools in the test container.")

    def registered_servers(self, home: Path) -> set[str]:
        file = _config_file()
        if not file.exists():
            return set()
        try:
            settings = json.loads(file.read_text(encoding="utf-8"))
        except (OSError, ValueError) as error:
            raise RuntimeError(f"could not read {file}: {error}") from error
        if not isinstance(settings, dict):
            raise RuntimeError(f"{file} is not a JSON object")
        servers = settings.get("mcpServers", {})
        if not isinstance(servers, dict):
            raise RuntimeError(f"mcpServers in {file} is not an object")
        return {
            name
            for name, entry in servers.items()
            if name.startswith("aef-")
            and isinstance(entry, dict)
            and isinstance(entry.get("env"), dict)
            and entry["env"].get("AEF_HOME") == str(home)
        }

    def _write(self, change: Any) -> None:
        file = _config_file()
        if file.exists():
            try:
                settings = json.loads(file.read_text(encoding="utf-8"))
            except (OSError, ValueError) as error:
                raise RuntimeError(f"could not read {file}: {error}") from error
            if not isinstance(settings, dict):
                raise RuntimeError(f"{file} is not a JSON object")
        else:
            settings = {}
        servers = settings.setdefault("mcpServers", {})
        if not isinstance(servers, dict):
            # pi-lens-ignore: jscpd:duplicate -- two hosts that happen to work alike, and each must be free to change
            raise RuntimeError(f"mcpServers in {file} is not an object")
        change(servers)
        save_settings(file, settings)

    def add_server(self, name: str, command: list[str], env: dict[str, str]) -> None:
        self._write(lambda servers: servers.__setitem__(name, {"type": "stdio", "command": command[0], "args": command[1:], "env": env, "tools": ["*"]}))

    def remove_server(self, name: str) -> None:
        self._write(lambda servers: servers.pop(name, None))

    def parse(self, path: Path) -> Session | None:
        data = _load(path)
        if not data or not isinstance(data.get("sessionId"), str):
            return None
        requests = data.get("requests")
        if not isinstance(requests, list):
            return None
        events: list[Event] = []
        stamps: list[str] = []
        tokens = {"input": 0, "output": 0, "cached": 0}
        line = 0
        for request in requests:
            line += 1
            if not isinstance(request, dict):
                continue
            if request.get("hiddenFromTranscript") or request.get("isHiddenFromTranscript"):
                continue
            message = request.get("message")
            text = message.get("text") if isinstance(message, dict) else None
            if not request.get("requestHiddenFromTranscript") and isinstance(text, str) and text:
                events.append(Event("user", line, text))
            timestamp = request.get("timestamp")
            if stamp := _stamp(timestamp):
                stamps.append(stamp)
            tokens["input"] += whole(request.get("promptTokens"))
            tokens["output"] += whole(request.get("completionTokens"))
            for part in request.get("response") or []:
                line += 1
                if isinstance(part, dict):
                    if event := _tool(part, line):
                        events.append(event)
            state = request.get("modelState")
            status = str(state.get("value") or "").lower() if isinstance(state, dict) else ""
            result = request.get("result")
            details = result.get("errorDetails") if isinstance(result, dict) else None
            error = _error_text(details)
            if status == "cancelled" or isinstance(details, dict) and details.get("code") == "canceled":
                line += 1
                events.append(Event("stopped", line))
            elif status == "failed" or details:
                line += 1
                events.append(Event("model_error", line, error, str(request.get("requestId") or line), "model", is_error=True))
        if not events:
            return None
        return Session(
            self.name,
            data["sessionId"],
            _stamp(data.get("creationDate")),
            _cwd(data.get("workingDirectory")),
            str(path),
            tuple(events),
            0.0,
            tokens,
            active_seconds(stamps),
        )
