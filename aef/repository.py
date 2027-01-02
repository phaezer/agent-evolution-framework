"""The git record of everything that was decided. A proposal waits on its own branch until the owner decides."""

from __future__ import annotations

import fcntl
import json
import os
import shutil
import subprocess
from collections.abc import Iterator
from contextlib import contextmanager
from pathlib import Path
from typing import Any

FOLDERS = ("proposals", "decisions", "configurations", "skills", "experiments")
CONFIG = "configurations/reflection.json"


def pretty(value: Any) -> str:
    return json.dumps(value, indent=2, sort_keys=True, ensure_ascii=False) + "\n"


class Repository:
    def __init__(self, root: Path) -> None:
        self.root = root

    def git(self, *args: str, ok: tuple[int, ...] = (0,)) -> str:
        env = {
            "PATH": os.environ.get("PATH", ""),
            "HOME": str(self.root),
            "GIT_CONFIG_GLOBAL": "/dev/null",
            "GIT_CONFIG_NOSYSTEM": "1",
            "GIT_AUTHOR_NAME": "AEF",
            "GIT_AUTHOR_EMAIL": "aef@localhost",
            "GIT_COMMITTER_NAME": "AEF",
            "GIT_COMMITTER_EMAIL": "aef@localhost",
        }
        done = subprocess.run(["git", "-c", "core.hooksPath=/dev/null", "-c", "commit.gpgsign=false", *args], cwd=self.root, env=env, capture_output=True, text=True, check=False)
        if done.returncode not in ok:
            raise RuntimeError(f"git {args[0]} failed: {done.stderr.strip() or done.stdout.strip()}")
        return done.stdout

    @contextmanager
    def lock(self) -> Iterator[None]:
        # pi-lens-ignore: unchecked-throwing-call-python, python-path-traversal -- a fixed name in AEF's own folder. If that cannot be written, the error must show
        with open(self.root.parent / ".repository.lock", "w") as handle:
            fcntl.flock(handle, fcntl.LOCK_EX)
            yield

    def init(self, config: dict[str, Any]) -> None:
        if (self.root / ".git").exists():
            return
        self.root.mkdir(parents=True, exist_ok=True)
        self.git("init", "-q", "-b", "main")
        for folder in FOLDERS:
            (self.root / folder).mkdir(exist_ok=True)
            (self.root / folder / ".gitkeep").touch()
        (self.root / CONFIG).write_text(pretty(config))
        self._commit("Start the record", {"AEF-Genesis": "1"})

    def _commit(self, subject: str, trailers: dict[str, str]) -> None:
        self.git("add", "-A")
        if self.git("status", "--porcelain").strip():
            self.git("commit", "-q", "-m", subject, "-m", "\n".join(f"{key}: {value}" for key, value in trailers.items()))

    def propose(self, proposal_id: str, version: int, content: dict[str, Any], content_hash: str) -> None:
        branch = f"proposal/{proposal_id}"
        known = self.git("branch", "--list", branch).strip()
        self.git("checkout", "-q", branch) if known else self.git("checkout", "-q", "-b", branch, "main")
        try:
            (self.root / "proposals" / f"{proposal_id}.json").write_text(pretty(content))
            if content["kind"] == "skill" and content["action"] != "deprecate":
                self._write({f"skills/{content['skill']}/SKILL.md": content["text"]})
            self._commit(f"Propose {proposal_id} v{version}", {"AEF-Proposal": proposal_id, "AEF-Content-Hash": content_hash, "AEF-Evidence": ",".join(content.get("evidence", [])[:20])})
        finally:
            self.git("checkout", "-q", "main")

    def archive(self, experiment: str, files: dict[str, str]) -> None:
        """Keep an experiment on a branch of its own. `main` never gets it, so it cannot touch what is in use."""
        self.git("checkout", "-q", "-b", f"experiment/{experiment}", "main")
        try:
            self._write({f"experiments/{experiment}/{name}": text for name, text in files.items()})
            self._commit(f"Experiment {experiment}", {"AEF-Experiment": experiment})
        finally:
            self.git("checkout", "-q", "main")

    def archived(self, experiment: str) -> str:
        return self.git("show", f"experiment/{experiment}:experiments/{experiment}/result.json", ok=(0, 128))

    def decide(self, item: dict[str, Any], content: dict[str, Any], config: dict[str, Any], skills: dict[str, str]) -> None:
        record = item["record"]
        branch = f"proposal/{record['proposal']}"
        merging = record["action"] == "approve" and bool(self.git("branch", "--list", branch).strip())
        if merging:
            # The branch is joined for its history only. Every file below is written from what the owner signed.
            self.git("merge", "-q", "--no-ff", "--no-commit", "-s", "ours", branch)
        (self.root / "proposals" / f"{record['proposal']}.json").write_text(pretty(content))
        (self.root / "decisions" / f"{record['seq']:05d}.json").write_text(pretty(item))
        (self.root / CONFIG).write_text(pretty(config))
        for folder in (self.root / "skills").iterdir():
            if folder.is_dir() and not folder.is_symlink():
                # pi-lens-ignore: unchecked-throwing-call-python -- a folder that stays would put a withdrawn skill in the record, so the error must show
                shutil.rmtree(folder)
            elif folder.name != ".gitkeep":
                folder.unlink()
        self._write(skills)
        self._commit(f"{record['action'].capitalize()} {record['proposal']}", {"AEF-Decision": item["hash"], "AEF-Proposal": record["proposal"]})

    def _write(self, files: dict[str, str]) -> None:
        for path, text in files.items():
            (self.root / path).parent.mkdir(parents=True, exist_ok=True)
            (self.root / path).write_text(text)

    def decisions(self) -> list[dict[str, Any]]:
        # pi-lens-ignore: unchecked-throwing-call-python -- a damaged decision must stop the check, never be skipped
        return [json.loads(file.read_text()) for file in sorted((self.root / "decisions").glob("*.json"))]

    def check(self, decided: dict[str, dict[str, Any]], hashes: set[str], config: dict[str, Any], skills: dict[str, str]) -> list[str]:
        """Compare the record with what the signed decisions allow. Returns every difference."""
        problems = []
        if self.git("status", "--porcelain").strip():
            problems.append("The git record has changes nobody committed.")
        expected = {f"{folder}/.gitkeep" for folder in FOLDERS} | {CONFIG}
        expected |= {f"proposals/{pid}.json" for pid in decided} | {f"decisions/{n:05d}.json" for n in range(1, len(hashes) + 1)}
        expected |= set(skills)
        for extra in sorted(set(self.git("ls-tree", "-r", "--name-only", "main").split()) - expected):
            problems.append(f"{extra} is in the git record without a signed decision.")
        for pid, content in decided.items():
            file = self.root / "proposals" / f"{pid}.json"
            if not file.exists() or file.read_text() != pretty(content):
                problems.append(f"proposals/{pid}.json differs from what was signed.")
        for path, text in skills.items():
            if not (self.root / path).is_file() or (self.root / path).read_text() != text:
                problems.append(f"{path} differs from what was signed.")
        if (self.root / CONFIG).read_text() != pretty(config):
            problems.append("The configuration differs from what was signed.")
        log = self.git("log", "--first-parent", "main", "--format=%h%x1f%(trailers:key=AEF-Decision,valueonly,separator=%x2C)%x1f%(trailers:key=AEF-Genesis,valueonly,separator=%x2C)")
        for row in log.strip().splitlines():
            commit, decision, genesis = row.split("\x1f")
            if not genesis.strip() and decision.strip() not in hashes:
                problems.append(f"Commit {commit} was made without a signed decision.")
        return problems
