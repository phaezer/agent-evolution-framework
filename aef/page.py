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
        # pi-lens-ignore: python-sleep-in-test -- not a test, it waits for another process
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


def port_of(home: Path) -> int:
    """Where the page of this data folder runs now, or the usual port."""
    try:
        port = int((home / "page.port").read_text())
    except (OSError, ValueError):
        return PORT
    return port if running(home, port) else PORT


def start(home: Path, port: int) -> None:
    """Run the page in the background, and return when it answers."""
    log = home / "page.log"
    # pi-lens-ignore: unchecked-throwing-call-python, python-path-traversal -- a fixed name in AEF's own folder. If that cannot be written, the error must show
    with open(log, "w") as out:
        started = subprocess.Popen([sys.executable, "-m", "aef", "ui", "serve", "--port", str(port)], stdin=subprocess.DEVNULL, stdout=out, stderr=out, start_new_session=True, env={**os.environ, "AEF_HOME": str(home)})
    until = time.monotonic() + 20
    while running(home, port) is None:
        if started.poll() is not None:
            raise RuntimeError(log.read_text().strip()[-500:].removeprefix("aef: ") or "The review page stopped as it started.")
        if time.monotonic() > until:
            started.terminate()
            raise RuntimeError(f"The review page did not start in 20 seconds. See {log}.")
        # pi-lens-ignore: python-sleep-in-test -- not a test, it waits for another process
        time.sleep(0.2)
    (home / "page.port").write_text(str(port))


def visit(address: str) -> bool:
    """Open a link in the browser. False when there is no browser or it failed."""
    program = browser()
    if program is None:
        return False
    try:
        # Nothing may reach stdout: it can carry the MCP connection.
        return subprocess.run([program, address], stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, check=False, timeout=10).returncode == 0
    except (OSError, subprocess.TimeoutExpired):
        return False


def show(home: Path, proposal: str, port: int | None = None) -> str:
    """Open the page at one proposal, and start it first when needed. Returns what to tell the user. Never raises."""
    port = port or port_of(home)
    address = f"http://localhost:{port}/#{proposal}"
    by_hand = f"The owner decides in a terminal with: aef tui {proposal}, or at {address} (start it with: aef ui up)."
    if browser() is None:
        return by_hand
    try:
        if running(home, port) is None:
            start(home, port)
    except (OSError, RuntimeError) as error:
        return f"The review page could not be opened. {error} {by_hand}"
    return f"The review page was opened for the owner at {address}." if visit(address) else by_hand
