"""What an MCP server proposal may hold, and which servers may run. Server text is untrusted until the owner signs it."""

from __future__ import annotations

import json
import re
import unicodedata
from pathlib import Path, PurePosixPath
from typing import Any

from aef.core.redact import redact
from aef.schemas import digest

NAME = re.compile(r"[a-z0-9]+(-[a-z0-9]+)*")
PACKAGE = {"pypi": re.compile(r"[A-Za-z0-9]([A-Za-z0-9._-]*[A-Za-z0-9])?"), "npm": re.compile(r"(@[a-z0-9~-][a-z0-9._~-]*/)?[a-z0-9~-][a-z0-9._~-]*")}
VERSION = re.compile(r"[0-9][A-Za-z0-9.+!-]*")
PINNED = re.compile(r"[A-Za-z0-9][A-Za-z0-9._-]*(\[[A-Za-z0-9,_-]+\])?==[0-9][A-Za-z0-9.+!]*")
SECRET = re.compile(r"[A-Z][A-Z0-9_]{1,63}")
IMAGE = re.compile(r"sha256:[0-9a-f]{64}")
HOSTS = ("pi", "claude-code", "opencode", "github-copilot-chat")
MAX_CODE = 60_000
# A secret of one of these names would change how the container itself runs.
RESERVED = {"PATH", "HOME", "LD_PRELOAD", "LD_LIBRARY_PATH", "PYTHONPATH", "PYTHONSTARTUP", "NODE_OPTIONS", "NODE_PATH"}


def hidden(text: str) -> list[str]:
    return sorted({f"U+{ord(c):04X}" for c in text if unicodedata.category(c) in ("Cc", "Cf", "Co", "Cs") and c not in "\n\t\r"})


def check_name(name: str) -> str:
    if len(name) > 40 or not NAME.fullmatch(name) or name == "aef":
        raise ValueError("A server name uses lowercase letters, numbers and single hyphens, 40 characters at most, and is not aef.")
    return name


def check_source(source: dict[str, Any]) -> None:
    if source.get("type") == "custom":
        if set(source) != {"type", "code", "requirements"}:
            raise ValueError("A server of your own has code and requirements.")
        code = source["code"]
        if not isinstance(code, str) or not 0 < len(code.strip()) <= MAX_CODE:
            raise ValueError(f"The code must have 1 to {MAX_CODE} characters.")
        if found := hidden(code):
            raise ValueError(f"The code has characters a reader cannot see: {', '.join(found[:5])}.")
        if redact(code) != code:
            raise ValueError("The code seems to contain a secret. Ask for it by name under secrets.")
        if len(source["requirements"]) > 20 or not all(isinstance(r, str) and PINNED.fullmatch(r) for r in source["requirements"]):
            raise ValueError("Write each requirement as name==version, at most 20.")
    elif source.get("type") == "package":
        if set(source) != {"type", "registry", "identifier", "version", "integrity"} or source["registry"] not in PACKAGE:
            raise ValueError("A package needs a registry (pypi or npm), an identifier, a version and its checksums.")
        if not PACKAGE[source["registry"]].fullmatch(source["identifier"]) or not VERSION.fullmatch(source["version"]):
            raise ValueError("That is not a valid package name with an exact version.")
        if not source["integrity"] or not all(isinstance(i, str) and i for i in source["integrity"]):
            raise ValueError("The registry gives no checksum for this package.")
    else:
        raise ValueError("A server comes from a package or from code of your own.")


def check_permissions(permissions: dict[str, Any], forbidden: tuple[Path, ...] = ()) -> None:
    """network: bool. folders: [{path, write}]. secrets: [NAME]. browser: true, or not there. Anything not named is not given."""
    if set(permissions) - {"browser"} != {"network", "folders", "secrets"} or not isinstance(permissions["network"], bool) or permissions.get("browser", True) is not True:
        raise ValueError("Permissions are exactly: network, folders and secrets, and browser when it is true.")
    folders, secrets = permissions["folders"], permissions["secrets"]
    if len(folders) > 5 or len(secrets) > 10:
        raise ValueError("At most 5 folders and 10 secrets.")
    for folder in folders:
        if set(folder) != {"path", "write"} or not isinstance(folder["write"], bool):
            raise ValueError("A folder has a path and write (true or false).")
        path = Path(folder["path"])
        if not PurePosixPath(folder["path"]).is_absolute() or str(path) != folder["path"] or any(c in folder["path"] for c in ":,\n") or path.resolve() != path:
            raise ValueError(f"{folder['path']!r} must be a full, direct path without links, colons or commas.")
        if any(path == p or path in p.parents or p in path.parents for p in forbidden):
            raise ValueError(f"{folder['path']} holds keys or settings that no server may see. Choose a narrower folder.")
    if len({f["path"] for f in folders}) != len(folders):
        raise ValueError("A folder is named twice.")
    for name in secrets:
        if not isinstance(name, str) or not SECRET.fullmatch(name) or name in RESERVED or name.startswith("AEF_"):
            raise ValueError(f"{name!r} is not a usable name for a secret. Use capitals, such as GITHUB_TOKEN.")


def check_calls(calls: list[dict[str, Any]]) -> None:
    """A test call names a tool, its arguments and a text that the answer must contain."""
    if not 1 <= len(calls) <= 10:
        raise ValueError("A server needs 1 to 10 test calls.")
    for call in calls:
        if set(call) != {"tool", "arguments", "expect"} or not isinstance(call["arguments"], dict) or not isinstance(call["tool"], str) or not isinstance(call["expect"], str) or not call["expect"].strip():
            raise ValueError("A test call has a tool, its arguments, and expect: a text the answer must contain.")
        if len(str(call)) > 8000:
            raise ValueError("A test call is too long.")


def harmless(permissions: dict[str, Any]) -> bool:
    """No network, folders or secrets, so a wrong test call can reach nothing of the owner's. A browser alone changes nothing about that."""
    return not (permissions["network"] or permissions["folders"] or permissions["secrets"])


def tool_hash(tool: dict[str, Any]) -> str:
    """Covers all that the model is told about a tool, so a server cannot change it after approval."""
    return digest({key: value for key, value in tool.items() if key != "_meta"})


def active_servers(trust: dict[str, dict[str, Any]]) -> dict[str, dict[str, Any]]:
    """The newest approved version of each server, as {name: {proposal, **content}}.

    Removed servers are left out. So are servers whose download permission was revoked. Revoking the newest version brings back the one before.
    """
    newest: dict[str, dict[str, Any]] = {}
    for pid, item in trust.items():
        content = item["content"]
        if item["status"] != "approved" or content["kind"] != "mcp":
            continue
        if content["server"] not in newest or content["server_version"] > newest[content["server"]]["server_version"]:
            newest[content["server"]] = {"proposal": pid, "approved_at": item["at"], **content}

    def allowed(content: dict[str, Any]) -> bool:
        install = content["install"]
        return content["action"] != "remove" and (install is None or trust.get(install, {}).get("status") == "approved")

    return {name: content for name, content in sorted(newest.items()) if allowed(content)}


def next_version(name: str, trust: dict[str, dict[str, Any]]) -> int:
    return max((t["content"]["server_version"] for t in trust.values() if t["content"]["kind"] == "mcp" and t["content"]["server"] == name), default=0) + 1


def check_install(content: dict[str, Any], forbidden: tuple[Path, ...]) -> None:
    check_name(content["server"])
    check_source(content["source"])
    if content["source"]["type"] != "package":
        raise ValueError("Only a package from outside needs permission to be downloaded.")
    check_permissions(content["permissions"], forbidden)
    check_calls(content["calls"])


def check_registration(content: dict[str, Any], trust: dict[str, dict[str, Any]], forbidden: tuple[Path, ...]) -> None:
    """Checked when a registration is filed and again when it is approved."""
    name = check_name(content["server"])
    current = active_servers(trust).get(name)
    if content["action"] not in ("register", "rollback", "remove"):
        raise ValueError(f"Unknown action: {content['action']}")
    if content["action"] != "register" and current is None:
        raise ValueError(f"The server {name} is not in use.")
    if content["base"] != (current["proposal"] if current else None):
        raise ValueError(f"The server {name} changed after this was written. Propose it again.")
    if content["server_version"] != next_version(name, trust):
        raise ValueError(f"Another version of {name} was decided first. Propose this again.")
    if content["action"] == "remove":
        return
    check_source(content["source"])
    check_permissions(content["permissions"], forbidden)
    if not IMAGE.fullmatch(content["image"]) or not content["command"] or not content["tools"]:
        raise ValueError("The registration needs a built image, its command and at least one tool.")
    if not content["hosts"] or set(content["hosts"]) - set(HOSTS):
        raise ValueError(f"Name the hosts: {', '.join(HOSTS)}.")
    if content["source"]["type"] == "package":
        install = trust.get(content["install"] or "")
        if not install or install["status"] != "approved" or install["content"]["kind"] != "mcp-install" or install["content"]["source"] != content["source"]:
            raise ValueError("The owner has not allowed this package to be downloaded.")
        allowed = install["content"]
        if [{key: run[key] for key in ("tool", "arguments", "expect")} for run in content["runs"]] != allowed["calls"]:
            if not harmless(allowed["permissions"]):
                raise ValueError("The test calls differ from the ones the owner allowed, and this server has permissions.")
            if content.get("first_calls") != allowed["calls"]:
                raise ValueError("The registration must show the test calls that the owner allowed first.")
    elif content["install"] is not None:
        raise ValueError("A server of your own has no download permission.")


def server_text(content: dict[str, Any]) -> str:
    """All that matters about a version as lines of text, to show what an update changes."""
    source = content["source"]
    shown = {key: content[key] for key in ("permissions", "hosts", "arguments", "command", "tools")} | {"source": {k: v for k, v in source.items() if k != "code"}}
    return json.dumps(shown, indent=2, sort_keys=True, ensure_ascii=False) + "\n" + source.get("code", "")
