"""Bring the owner to the review page when the agent needs an approval. It opens the page and decides nothing."""

from __future__ import annotations

import json
import os
import shutil
import signal
import subprocess
import sys
import time
import urllib.request
from pathlib import Path
from typing import Any

from aef.schemas import digest

PORT = 8377


def identity(home: Path) -> dict[str, Any]:
    """What the page answers, so that another program or another data folder on this port is not taken for it."""
    return {"aef": digest(str(home.resolve())), "pid": os.getpid()}


def running(home: Path, port: int = PORT) -> int | None:
    """The process that serves the page for this data folder, if there is one."""
    direct = urllib.request.build_opener(urllib.request.ProxyHandler({}))
    try:
        with direct.open(f"http://127.0.0.1:{port}/api/page", timeout=2) as answer:
            found = json.loads(answer.read(1000))
    except (OSError, ValueError):
        return None
    ours = isinstance(found, dict) and found.get("aef") == identity(home)["aef"] and isinstance(found.get("pid"), int) and found["pid"] > 1
    return found["pid"] if ours else None


def stop(home: Path, port: int = PORT) -> bool:
    pid = running(home, port)
    if pid is None:
        return False
    try:
        os.kill(pid, signal.SIGTERM)
    except ProcessLookupError:
        return True
    for _ in range(50):
        if running(home, port) is None:
            return True
        time.sleep(0.1)
    raise RuntimeError(f"The review page (process {pid}) did not stop.")


def browser() -> str | None:
    """The program that opens a link. AEF_BROWSER names another one, and empty means never open anything."""
    chosen = os.environ.get("AEF_BROWSER")
    if chosen is not None:
        return chosen or None
    if os.environ.get("SSH_CONNECTION"):
        return None
    if sys.platform == "darwin":
        return "open"
    return shutil.which("xdg-open") if os.environ.get("DISPLAY") or os.environ.get("WAYLAND_DISPLAY") else None


def show(home: Path, proposal: str, port: int = PORT) -> str:
    """Open the page at one proposal, and start it first when needed. Returns what to tell the user. Never raises."""
    address = f"http://localhost:{port}/#{proposal}"
    by_hand = f"The owner decides at {address} (start it with: aef ui)."
    program = browser()
    if program is None:
        return by_hand
    try:
        if running(home, port) is None:
            with open(home / "page.log", "w") as log:
                started = subprocess.Popen([sys.executable, "-m", "aef", "ui", "--background", "--port", str(port)], stdin=subprocess.DEVNULL, stdout=log, stderr=log, start_new_session=True, env={**os.environ, "AEF_HOME": str(home)})
            until = time.monotonic() + 20
            while running(home, port) is None:
                if started.poll() is not None or time.monotonic() > until:
                    return f"The review page could not be opened. Another program may use port {port}. {by_hand}"
                time.sleep(0.2)
        # Nothing may reach stdout: it carries the MCP connection.
        done = subprocess.run([program, address], stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, check=False, timeout=10)
    except (OSError, subprocess.TimeoutExpired):
        return by_hand
    return f"The review page was opened for the owner at {address}." if done.returncode == 0 else by_hand
