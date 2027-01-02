"""Try a skill: the same tasks with and without it, each in a fresh container without network, credentials or host files."""

from __future__ import annotations

import fcntl
import os
import re
import subprocess
import sys
import tempfile
from collections.abc import Callable, Iterator
from contextlib import contextmanager
from pathlib import Path
from typing import TYPE_CHECKING, Any

from aef.adapters.registry import adapter
from aef.core.redact import redact
from aef.core.skills.rules import active_versions, check_tests, parse_skill
from aef.telemetry import traced

if TYPE_CHECKING:
    from aef.service import Service

IMAGE = os.environ.get("AEF_TRIAL_IMAGE", "python:3.12-slim")
MAX_REPEATS = 5
LIMITS = ["--network", "none", "--read-only", "--cap-drop", "ALL", "--security-opt", "no-new-privileges", "--user", "65534:65534", "--pids-limit", "256", "--memory", "1g", "--cpus", "2"]
# tool(container, prompt, skills folder or None, model) -> {"finished", "skill_read", "cost", "note"}
Runner = Callable[[str, str, Path | None, str], dict[str, Any]]


def _docker(*args: str, text: str | None = None, timeout: int = 150) -> subprocess.CompletedProcess[str]:
    return subprocess.run(["docker", *args], input=text, capture_output=True, text=True, check=False, timeout=timeout)


@contextmanager
def sandbox() -> Iterator[str]:
    """An empty /work in memory. Nothing of this machine is mounted."""
    made = _docker("run", "-d", "--rm", "--init", *LIMITS, "--tmpfs", "/work:rw,exec,mode=1777,size=256m", "--tmpfs", "/tmp:rw,mode=1777,size=64m", "-e", "HOME=/work", "-w", "/work", IMAGE, "sleep", "1800", timeout=600)
    if made.returncode:
        raise RuntimeError(f"The test container did not start: {made.stderr.strip()[-300:]}")
    container = made.stdout.strip()
    try:
        yield container
    finally:
        _docker("kill", container)


def _one(test: dict[str, Any], arm: str, text: str | None, model: str, run: Runner) -> dict[str, Any]:
    result: dict[str, Any] = {"test": test["name"], "arm": arm, "outcome": "error", "skill_read": False, "cost": 0.0, "seconds": 0, "tokens": 0, "calls": 0, "note": ""}
    with sandbox() as container, tempfile.TemporaryDirectory(prefix="aef-skill-") as folder:
        for path, content in test["files"].items():
            put = _docker("exec", "-i", container, "sh", "-c", 'mkdir -p "$(dirname "$1")" && cat > "$1"', "sh", f"/work/{path}", text=content)
            if put.returncode:
                return result | {"note": f"The file {path} could not be written."}
        skills = None
        if text is not None:
            skills = Path(folder)
            (skills / parse_skill(text)["name"]).mkdir()
            (skills / parse_skill(text)["name"] / "SKILL.md").write_text(text)
        done = run(container, test["prompt"], skills, model)
        result |= {"skill_read": done["skill_read"], "cost": done["cost"], **{key: done.get(key, 0) for key in ("seconds", "tokens", "calls")}, "note": redact(done["note"])[:300]}
        if not done["finished"]:
            return result
        try:
            check = _docker("exec", "-w", "/work", container, "timeout", "60", "bash", "-c", test["check"])
            alive = _docker("exec", container, "true").returncode == 0
        except subprocess.TimeoutExpired:
            return result | {"note": "The check did not finish."}
        if not alive:
            return result | {"note": "The container stopped before the check."}
        return result | {"outcome": "pass" if check.returncode == 0 else "fail", "note": redact((check.stdout + check.stderr).strip()[-300:])}


def running(home: Path) -> bool:
    """Whether a test holds the lock. The system frees it even when the test was killed."""
    try:
        # pi-lens-ignore: python-path-traversal -- a fixed name in AEF's own folder
        with open(home / ".trial.lock") as lock:
            fcntl.flock(lock, fcntl.LOCK_SH | fcntl.LOCK_NB)
    # pi-lens-ignore: unreachable-except -- nothing before it catches this
    except FileNotFoundError:
        return False
    except BlockingIOError:
        return True
    return False


@traced
def run_trial(service: Service, proposal_id: str, model: str, repeats: int = 3, host: str = "pi", run: Runner | None = None, say: Callable[[str], None] = lambda _: None) -> dict[str, Any]:
    """Run each test `repeats` times with the proposed text and with what is in use today, then keep the result."""
    if not 1 <= repeats <= MAX_REPEATS:
        raise ValueError(f"Repeat each test 1 to {MAX_REPEATS} times.")
    item = service.proposal(proposal_id)
    if item["kind"] != "skill" or item["action"] == "deprecate":
        raise ValueError(f"{proposal_id} holds no skill to test.")
    parse_skill(item["text"])
    with service.connect() as conn:
        current = active_versions(service.trust(conn)).get(item["skill"])
    before = current["text"] if current and current["proposal"] != proposal_id else None
    runner = run or adapter(host).run_task
    # pi-lens-ignore: unchecked-throwing-call-python, python-path-traversal -- a fixed name in AEF's own folder. If that cannot be written, the error must show
    with open(service.home / ".trial.lock", "w") as lock:
        try:
            fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
        except BlockingIOError:
            raise ValueError("Another skill test is running. Wait for it to end.") from None
        runs = []
        for number in range(repeats):
            for test in check_tests(item["tests"]):
                for arm, text in (("before", before), ("after", item["text"])):
                    runs.append(_one(test, arm, text, model, runner))
                    say(f"{number + 1}/{repeats}  {test['name']}  {'with the proposed text' if arm == 'after' else 'as it is today'}: {runs[-1]['outcome']}")
        return service.skills.record_trial(proposal_id, item["content_hash"], model, IMAGE, runs)


def start_trial(service: Service, proposal_id: str, model: str, repeats: int) -> dict[str, Any]:
    """Run a test in the background, because it can take longer than a tool call may."""
    if not re.fullmatch(r"[\w.-]+/[\w./:@-]+", model):
        raise ValueError("Name the model as provider/model.")
    item = service.proposal(proposal_id)
    if item["kind"] != "skill" or item["status"] != "proposed" or item["action"] == "deprecate":
        raise ValueError(f"{proposal_id} is not a skill draft waiting for the owner.")
    # pi-lens-ignore: unchecked-throwing-call-python, python-path-traversal -- a fixed name in AEF's own folder. If that cannot be written, the error must show
    with open(service.home / "trial.log", "w") as log:
        # The model goes in the environment: cleanup tools such as claude-mem kill background processes with a Claude model in their arguments.
        command = [sys.executable, "-m", "aef", "skill", "test", proposal_id, "--repeats", str(repeats)]
        subprocess.Popen(command, stdin=subprocess.DEVNULL, stdout=log, stderr=log, start_new_session=True, env={**os.environ, "AEF_HOME": str(service.home), "AEF_TRIAL_MODEL": model, "AEF_TRIAL_FOR_AGENT": "1"})
    return {"status": "started", "runs": 2 * repeats * len(item["tests"]), "read": f"read_skill {item['skill']} version {item['skill_version']}"}
