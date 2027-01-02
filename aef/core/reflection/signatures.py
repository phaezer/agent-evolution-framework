"""Turn one failed call into a stable signature. Fixed rules, no model, so the same log always reads the same."""

from __future__ import annotations

import os
import re
import shlex
from dataclasses import dataclass
from typing import Any

from aef.schemas import Event

SHELL_TOOLS = {"bash", "shell", "ctx_execute", "powershell"}
_SKIP = {"cd", "set", "export", "sudo", "env", "time", "for", "while", "if", "do", "then", "command", "exec", "nohup", "timeout", "{", "(", "!"}
_QUIET = {"grep", "egrep", "rg", "which", "command", "diff", "cmp", "test", "[", "pgrep", "type"}
_CHECKS = re.compile(r"\b(pytest|npm (?:run )?test|npm t|vitest|jest|cargo test|go test|tsc|ruff|eslint|mypy|make (?:test|check|lint))\b")
_EXIT = re.compile(r"(?:Command exited with code|Exit code) (\d+)")
_SEARCH_HIT = re.compile(r"^(?:\S+:)?\d+[:-]")
_ERROR_WORDS = re.compile(r"(?i)error|not found|no such|denied|cannot|can't|failed|invalid|fatal|exception|unknown|unable|traceback")
_BAD_OPTION = re.compile(r"(?i)invalid (?:value|option|argument)|unknown (?:option|flag|argument)|unrecognized (?:option|argument)|illegal option|unexpected argument")
_NOT_FOUND = [
    re.compile(r"command not found: ([\w.+-]+)"),
    re.compile(r"(?:^|[\s:])([\w.+-]+): command not found"),
    re.compile(r"(?:^|\n)(?:/bin/)?sh: (?:\d+: )?([\w.+-]+): not found"),
]


@dataclass(frozen=True)
class Reading:
    signature: str
    family: str
    noise: bool = False


def program_of(args: dict[str, Any]) -> str:
    """The first real program in a shell command, or an empty string."""
    command = str(args.get("command") or args.get("code") or "")
    for part in re.split(r"&&|\|\||[;\n|]", command):
        try:
            words = shlex.split(part, comments=True)
        except ValueError:
            words = part.split()
        while words and (words[0] in _SKIP or re.match(r"^\w+=", words[0])):
            if words[0] in ("cd", "set", "export", "for", "nohup", "timeout"):
                words = []
                break
            words = words[1:]
        if words and re.match(r"^[\w./+~\[-]+$", words[0]):
            return os.path.basename(words[0]) or words[0]
    return ""


def normalise(line: str) -> str:
    """Strip what changes between runs: paths, numbers, hashes, quoted values."""
    line = re.sub(r"(\"[^\"]*\"|'[^']*'|`[^`]*`)", "<value>", line.strip())
    line = re.sub(r"\S*/\S+", "<path>", line)
    line = re.sub(r"\b[0-9a-f]{7,}\b", "<id>", line)
    line = re.sub(r"\d+", "<n>", line)
    return re.sub(r"\s+", " ", line)[:90].lower()


def read_failure(event: Event) -> Reading:
    """Name the failure. Order matters: the most specific rule wins."""
    text = event.text
    low = text.lower()
    tail = text[-3000:]
    shell = event.tool.lower() in SHELL_TOOLS
    program = program_of(event.args) if shell else ""
    who = program or event.tool.lower()
    body = _EXIT.sub("", tail).strip()
    exit_code = _EXIT.search(tail) or _EXIT.search(text[:60])
    # Search hits quote other people's text ("file.lua:388: approval denied"). Only the rest can be this command's own error.
    own = "\n".join(line for line in tail.splitlines() if not _SEARCH_HIT.match(line)) if shell else tail
    own_low = own.lower()

    if event.kind == "model_error":
        return Reading(_model_error(low), "environment")
    # pi-lens-ignore: no-identity-operator-on-literals -- the word is inside a text, it is not an operator
    if "context-mode:" in low[:200] or "this session is isolated in the worktree" in low:
        return Reading(f"host-limit:{event.tool.lower()}", "environment")
    for pattern in _NOT_FOUND:
        if found := pattern.search(tail):
            return Reading(f"missing-command:{found.group(1)}", "missing-capability")
    if not shell and re.search(r"(?:tool|function) \S+ (?:was )?not found|no such tool|unknown tool", low):
        return Reading(f"missing-tool:{event.tool.lower()}", "missing-capability")
    if shell and _CHECKS.search(str(event.args.get("command") or "")):
        return Reading(f"check-failed:{who}", "normal-work", noise=True)
    if re.search(r"no such file or directory|enoent|file does not exist|path does not exist", low):
        return Reading("missing-path", "procedure")
    if shell and exit_code and exit_code.group(1) == "1" and not _ERROR_WORDS.search(body) and _has_quiet(event.args):
        return Reading(f"no-match:{who}", "normal-work", noise=True)
    if re.search(r"could not find the exact text|string to replace not found|oldtext|old_string", low) and not shell:
        return Reading(f"edit-mismatch:{event.tool.lower()}", "procedure")
    if re.search(r"timed out|timeout exceeded|deadline exceeded", own_low):
        return Reading(f"timeout:{who}", "environment")
    if re.search(r"econnrefused|ehostunreach|enotfound|etimedout|connection refused|could not resolve host|network is unreachable", own_low):
        return Reading(f"network:{who}", "environment")
    if re.search(r"permission denied|unauthorized|forbidden|authentication failed|not logged in|\b401\b|\b403\b", own_low):
        return Reading(f"access:{who}", "environment")
    if _BAD_OPTION.search(own):
        option = re.search(r"(?<![\w-])--?[a-zA-Z][\w-]*", next(line for line in own.splitlines() if _BAD_OPTION.search(line)))
        return Reading(f"usage:{option.group(0) if option else who}", "procedure")
    lines = [line for line in body.splitlines() if line.strip() and not _SEARCH_HIT.match(line)]
    telling = next((line for line in reversed(lines) if _ERROR_WORDS.search(line)), lines[-1] if lines else "no output")
    return Reading(f"other:{who}:{normalise(telling)}", "unclassified")


def _model_error(low: str) -> str:
    """Why the model could not answer. Being logged out is a different problem from a dead network."""
    if re.search(r"not logged in|/login|invalid api key|authentication", low):
        return "model:login"
    if re.search(r"credit balance|quota|billing|usage limit", low):
        return "model:credit"
    if re.search(r"issue with the selected model|model.{0,40}(?:not exist|not found)", low):
        return "model:unavailable"
    if re.search(r"ehostunreach|econn|enotfound|etimedout|network|socket|timed out", low):
        return "network:model"
    return "model:error"


def _has_quiet(args: dict[str, Any]) -> bool:
    words = set(re.findall(r"[\w\[]+", str(args.get("command") or "")))
    return bool(words & _QUIET)
