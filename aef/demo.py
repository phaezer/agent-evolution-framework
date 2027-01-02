"""Made-up sessions in a database of their own. Also the fixture the tests use."""

from __future__ import annotations

import json
import os
import secrets
from collections.abc import Callable
from pathlib import Path
from typing import Any

import psycopg
from psycopg import sql

from aef.service import Service

PASSPHRASE = "demo passphrase"
Step = tuple[str, dict[str, Any], str, bool]


def write_session(folder: Path, name: str, prompt: str, steps: list[Step], day: int = 1, follow_ups: list[str] | None = None, call_prefix: str | None = None) -> Path:
    """Write one file in the format Pi uses."""
    stamp = f"2026-03-{day:02d}T09:00:00.000Z"
    lines: list[dict[str, Any]] = [{"type": "session", "version": 3, "id": name, "timestamp": stamp, "cwd": "/work/shop"}]

    def message(body: dict[str, Any]) -> None:
        lines.append({"type": "message", "id": f"{name}-{len(lines)}", "parentId": None, "timestamp": stamp, "message": body})

    message({"role": "user", "content": [{"type": "text", "text": prompt}]})
    for number, (tool, args, output, failed) in enumerate(steps):
        call = f"{call_prefix or name}-call-{number}"
        message({"role": "assistant", "content": [{"type": "toolCall", "id": call, "name": tool, "arguments": args}], "stopReason": "toolUse", "usage": {"cost": {"total": 0.01}}})
        message({"role": "toolResult", "toolCallId": call, "toolName": tool, "content": [{"type": "text", "text": output}], "isError": failed, "durationMs": 120})
    for text in follow_ups or []:
        message({"role": "user", "content": [{"type": "text", "text": text}]})
    folder.mkdir(parents=True, exist_ok=True)
    file = folder / f"{name}.jsonl"
    # pi-lens-ignore: python-path-traversal -- made-up sessions in a temporary folder
    file.write_text("\n".join(json.dumps(line) for line in lines) + "\n")
    return file


def fail(command: str, output: str, code: int = 1) -> Step:
    return "bash", {"command": command}, f"{output}\n\nCommand exited with code {code}", True


def good(command: str, output: str = "ok") -> Step:
    return "bash", {"command": command}, output, False


def sample(folder: Path) -> None:
    """Twelve sessions: one missing program in four of them, one wrong habit in three, and unrelated one-off failures."""
    no_pandoc = "zsh: command not found: pandoc"
    mismatch: Step = ("edit", {"path": "src/cart.ts", "oldText": "Math.round(sum)"}, "Could not find the exact text in src/cart.ts. The old text must match exactly.", True)
    write_session(folder, "s01", "Turn the release notes into a Word file", [good("ls docs", "notes.md"), fail("pandoc docs/notes.md -o notes.docx", no_pandoc, 127)], 1)
    write_session(folder, "s02", "Fix the rounding in the cart total", [good("rg round src"), mismatch, ("read", {"path": "src/cart.ts"}, "...", False), ("edit", {"path": "src/cart.ts", "oldText": "round(total)"}, "Edited.", False)], 2)
    write_session(folder, "s03", "Add a health check route", [good("npm run build"), fail("npm test", "1 failing\nexpected 200, got 404")], 3)
    write_session(folder, "s04", "Export the price list as a PDF", [fail("pandoc prices.md -o prices.pdf", no_pandoc, 127)], 4)
    write_session(folder, "s05", "Why is the build slow?", [fail("curl https://registry.example/stat", "curl: (6) Could not resolve host: registry.example", 6), good("curl https://registry.example/stat")], 5)
    write_session(folder, "s06", "Rename the discount field", [mismatch, good("git diff")], 6)
    write_session(folder, "s07", "Find unused exports", [fail("grep -rn legacyPrice src", "")], 7)
    write_session(folder, "s08", "Convert the handbook to docx for the legal team", [fail("which pandoc && pandoc handbook.md -o handbook.docx || pandoc --version", no_pandoc, 127)], 8)
    write_session(folder, "s09", "Update the dependencies", [good("npm outdated"), good("npm update")], 9)
    write_session(folder, "s10", "Tidy the cart module", [mismatch], 10)
    write_session(folder, "s11", "Make the changelog a Word document", [fail("pandoc CHANGELOG.md -o changelog.docx", no_pandoc, 127)], 11)
    write_session(folder, "s12", "Deploy the preview", [fail("gh pr create", "gh: authentication failed. Run gh auth login", 4)], 12)


def prepare(folder: Path, admin: str, sessions: Callable[[Path], None] = sample, key: bool = True) -> tuple[Service, Callable[[], None]]:
    """A service with its own folder and database, and a function that removes the database."""
    files = folder / "sessions"
    files.mkdir(parents=True)
    os.environ["AEF_PI_SESSIONS"] = str(files)
    os.environ["AEF_CLAUDE_SESSIONS"] = str(folder / "none")
    os.environ["AEF_OPENCODE_DATA"] = str(folder / "none")
    os.environ["AEF_COPILOT_CHAT_USER"] = str(folder / "none")
    os.environ["AEF_ADMIN_DSN"] = admin
    name = f"aef_tmp_{secrets.token_hex(5)}"
    service = Service(folder / "home")
    service.setup(name)
    if key:
        service.create_key(PASSPHRASE)
    sessions(files)
    service.ingest()

    def clean() -> None:
        with psycopg.connect(admin, autocommit=True) as conn:
            # pi-lens-ignore: sqlalchemy-execute-raw-query, python.sqlalchemy.security.sqlalchemy-execute-raw-query.sqlalchemy-execute-raw-query -- psycopg quotes the name
            conn.execute(sql.SQL("DROP DATABASE IF EXISTS {} WITH (FORCE)").format(sql.Identifier(name)))  # nosemgrep: python.sqlalchemy.security.sqlalchemy-execute-raw-query.sqlalchemy-execute-raw-query
            for role in ("agent", "owner"):
                # pi-lens-ignore: sqlalchemy-execute-raw-query, python.sqlalchemy.security.sqlalchemy-execute-raw-query.sqlalchemy-execute-raw-query -- psycopg quotes the name
                conn.execute(sql.SQL("DROP ROLE IF EXISTS {}").format(sql.Identifier(f"{name}_{role}")))  # nosemgrep: python.sqlalchemy.security.sqlalchemy-execute-raw-query.sqlalchemy-execute-raw-query

    return service, clean
