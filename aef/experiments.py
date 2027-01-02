"""Experiments: try several candidates against today, keep every result, and turn a winner into a proposal. None of it changes what is in use."""

from __future__ import annotations

import fcntl
import json
import os
import re
import subprocess
import sys
import tempfile
from collections.abc import Callable
from pathlib import Path
from typing import TYPE_CHECKING, Any

from psycopg.types.json import Jsonb

from aef.adapters.registry import adapter
from aef.core.evaluation.metrics import summarize
from aef.core.evaluation.replay import replay
from aef.core.evaluation.rules import TODAY, active_benchmarks, check_labels, judge_effect, judge_replay, judge_runs, next_benchmark
from aef.core.memory.embed import embedder
from aef.core.meta.rules import active_history, active_methods
from aef.core.redact import redact
from aef.core.skills.rules import active_versions, check_tests, difference, parse_skill
from aef.repository import pretty
from aef.schemas import MAX_REASON, digest
from aef.telemetry import traced
from aef.trial import IMAGE, MAX_REPEATS, Runner, _one

if TYPE_CHECKING:
    from aef.service import Service

Say = Callable[[str], None]
MODEL = re.compile(r"[\w.-]+/[\w./:@-]+")
FOLLOWED = ("skill", "mcp", "knowledge", "consolidation", "configuration", "method")  # Kinds whose approval changes how the agent works.


def _reason(text: str) -> str:
    text = redact(" ".join(text.split()))
    if not 10 <= len(text) <= MAX_REASON:
        raise ValueError(f"The reason must have 10 to {MAX_REASON} characters. It has {len(text)}.")
    return text


class Experiments:
    def __init__(self, service: Service) -> None:
        self.service = service

    def _trust(self) -> dict[str, dict[str, Any]]:
        with self.service.connect() as conn:
            return self.service.trust(conn)

    # Benchmarks: the tests are signed before anyone sees how a candidate does on them.

    def benchmarks(self) -> list[dict[str, Any]]:
        return [{"skill": name, "version": b["benchmark_version"], "proposal": b["proposal"], "approved_at": b["approved_at"], "tests": b["tests"]} for name, b in active_benchmarks(self._trust()).items()]

    @traced
    def propose_benchmark(self, skill: str, tests: list[dict[str, Any]], reason: str, author: str = "agent") -> str:
        trust = self._trust()
        current = active_benchmarks(trust).get(skill)
        if current and current["tests"] == tests:
            raise ValueError("This is the same as the benchmark in use.")
        version = next_benchmark(skill, trust)
        title = f"{'Change the' if current else 'New'} benchmark for the skill {skill}"
        return self.service._propose_change({"kind": "benchmark", "subject": f"benchmark:{skill}:{version}", "skill": skill, "benchmark_version": version, "title": title, "tests": tests, "reason": _reason(reason)}, author)

    # Running

    def _benchmark(self, skill: str, trust: dict[str, dict[str, Any]]) -> dict[str, Any]:
        found = active_benchmarks(trust).get(skill)
        if not found:
            raise ValueError(f"The skill {skill} has no approved benchmark. Propose one first. The owner signs it before anything is compared.")
        return found

    def _check_skill(self, skill: str, candidates: dict[str, str], model: str, repeats: int) -> tuple[dict[str, Any], dict[str, Any] | None]:
        check_labels(list(candidates))
        if not MODEL.fullmatch(model):
            raise ValueError("Name the model as provider/model.")
        if not 1 <= repeats <= MAX_REPEATS:
            raise ValueError(f"Repeat each test 1 to {MAX_REPEATS} times.")
        trust = self._trust()
        benchmark, current = self._benchmark(skill, trust), active_versions(trust).get(skill)
        for label, text in candidates.items():
            if parse_skill(text)["name"] != skill:
                raise ValueError(f"The candidate {label} is not a text for the skill {skill}.")
        texts = [*candidates.values(), *([current["text"]] if current else [])]
        if len(set(texts)) != len(texts):
            raise ValueError("Two candidates are the same, or one is the version in use.")
        return benchmark, current

    @traced
    def run_skill(self, skill: str, candidates: dict[str, str], model: str, repeats: int = 3, host: str = "pi", run: Runner | None = None, say: Say = lambda _: None) -> dict[str, Any]:
        """Run the signed benchmark with each candidate and with what is in use today, in containers without network."""
        benchmark, current = self._check_skill(skill, candidates, model, repeats)
        arms = {TODAY: current["text"] if current else None, **candidates}
        runner = run or adapter(host).run_task
        # pi-lens-ignore: unchecked-throwing-call-python, python-path-traversal -- a fixed name in AEF's own folder. If that cannot be written, the error must show
        with open(self.service.home / ".trial.lock", "w") as lock:
            try:
                fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
            except BlockingIOError:
                raise ValueError("Another test is running. Wait for it to end.") from None
            runs = []
            for number in range(repeats):
                for test in check_tests(benchmark["tests"]):
                    for label, text in arms.items():
                        runs.append(_one(test, label, text, model, runner))
                        say(f"{number + 1}/{repeats}  {test['name']}  {label}: {runs[-1]['outcome']}")
        record = {
            "kind": "skill",
            "subject": skill,
            "model": model,
            "image": IMAGE,
            "benchmark": {"proposal": benchmark["proposal"], "version": benchmark["benchmark_version"], "content_hash": benchmark["content_hash"]},
            "base": current["proposal"] if current else None,
            "candidates": candidates,
            "runs": runs,
            "summary": judge_runs(runs, list(candidates)),
        }
        return self._keep(record, {f"{label}.md": text for label, text in candidates.items()})

    def start_skill(self, skill: str, candidates: dict[str, str], model: str, repeats: int) -> dict[str, Any]:
        """Run in the background, because it takes longer than a tool call may."""
        benchmark, _ = self._check_skill(skill, candidates, model, repeats)
        folder = Path(tempfile.mkdtemp(prefix="candidates-", dir=self.service.home))
        for label, text in candidates.items():
            (folder / f"{label}.md").write_text(text)
        # pi-lens-ignore: unchecked-throwing-call-python, python-path-traversal -- a fixed name in AEF's own folder. If that cannot be written, the error must show
        with open(self.service.home / "experiment.log", "w") as log:
            command = [sys.executable, "-m", "aef", "experiment", "skill", skill, *(str(folder / f"{label}.md") for label in candidates), "--repeats", str(repeats)]
            # The model goes in the environment, for the reason given in start_trial.
            subprocess.Popen(command, stdin=subprocess.DEVNULL, stdout=log, stderr=log, start_new_session=True, env={**os.environ, "AEF_HOME": str(self.service.home), "AEF_TRIAL_MODEL": model, "AEF_CANDIDATES": str(folder)})
        return {"status": "started", "runs": repeats * len(benchmark["tests"]) * (len(candidates) + 1), "read": "list_experiments"}

    @traced
    def run_settings(self, candidates: dict[str, dict[str, Any]]) -> dict[str, Any]:
        """Replay the recorded sessions under other settings for memory and reflection. Uses no model and costs nothing."""
        from aef.service import check_config

        check_labels(list(candidates))
        service = self.service
        with service.connect() as conn:
            trust = service.trust(conn)
            today = service._config_from(trust)
            full = {label: check_config({**today, **changes}) for label, changes in candidates.items()}
            if any(config == today for config in full.values()) or len({digest(c) for c in full.values()}) != len(full):
                raise ValueError("Two candidates are the same, or one is the settings in use.")
            rows = conn.execute(
                "SELECT DISTINCT ON (m.key) s.task_id, s.host, s.started_at, m.embedding FROM memories m JOIN sessions s ON m.key = 'session:' || s.task_id WHERE m.embedder = %s AND length(m.title) >= 12 ORDER BY m.key, m.seq DESC",
                [embedder().name],
            ).fetchall()
            evidence = service._evidence(conn)
        sessions = [{"task_id": r["task_id"], "host": r["host"], "started_at": r["started_at"], "vector": r["embedding"].to_list()} for r in rows]
        if len(sessions) < 10:
            raise ValueError(f"Too little to replay: {len(sessions)} sessions, and 10 are needed.")
        arms = replay(sessions, evidence, {TODAY: today, **full}, embedder().embed)
        record = {"kind": "configuration", "subject": "settings", "embedder": embedder().name, "base": today, "candidates": full, "summary": judge_replay(arms, list(full))}
        return self._keep(record, {f"{label}.json": pretty(config) for label, config in full.items()})

    # The archive

    def _keep(self, record: dict[str, Any], files: dict[str, str]) -> dict[str, Any]:
        service = self.service
        # The same order of locks as in Service.decide, so that the two never wait for each other.
        with service.connect() as conn, service._proposal_lock(conn):
            number = conn.execute("SELECT count(*) AS n FROM experiments").fetchone()
            # pi-lens-ignore: unchecked-throwing-call-python -- reads back what was written on the same line
            record = {"number": (number or {"n": 0})["n"] + 1, **json.loads(json.dumps(record))}
            experiment = "X-" + digest(record)[:16]
            conn.execute("INSERT INTO experiments (id, kind, subject, record) VALUES (%s, %s, %s, %s)", [experiment, record["kind"], record["subject"], Jsonb(record)])
            service._audit(conn, "rules", "experiment finished", {"experiment": experiment, "about": record["subject"], "winner": record["summary"]["winner"]})
            with service.repository.lock():
                service.repository.archive(experiment, {"result.json": pretty(record), **files})
        return {"id": experiment, **record}

    def _load(self, row: dict[str, Any]) -> dict[str, Any]:
        intact = row["id"] == "X-" + digest(row["record"])[:16] and self.service.repository.archived(row["id"]) == pretty(row["record"])
        return {"id": row["id"], "at": row["created_at"].isoformat(timespec="seconds"), "intact": intact, **row["record"]}

    def list(self, limit: int = 50) -> list[dict[str, Any]]:
        """Newest first, without the texts and single runs."""
        with self.service.connect() as conn:
            rows = conn.execute("SELECT * FROM experiments ORDER BY seq DESC LIMIT %s", [limit]).fetchall()
        return [{k: v for k, v in self._load(row).items() if k not in ("candidates", "runs")} for row in rows]

    def read(self, experiment: str) -> dict[str, Any]:
        with self.service.connect() as conn:
            row = conn.execute("SELECT * FROM experiments WHERE id = %s", [experiment]).fetchone()
        if not row:
            raise ValueError(f"No experiment {experiment}.")
        return self._load(row)

    def compare(self, experiment: str, first: str, second: str) -> str:
        """The changed lines between two candidates."""
        found = self.read(experiment)["candidates"]
        if missing := {first, second} - set(found):
            raise ValueError(f"{experiment} has no candidate {', '.join(sorted(missing))}.")
        a, b = (found[label] if isinstance(found[label], str) else pretty(found[label]) for label in (first, second))
        return difference(a, b)

    # From winner to proposal. The owner still signs the exact text.

    @traced
    def promote(self, experiment: str, candidate: str, reason: str, evidence: list[str] | None = None, author: str = "agent") -> str:
        found = self.read(experiment)
        if not found["intact"]:
            raise ValueError("The stored result was altered. Run the experiment again.")
        if candidate not in found["candidates"]:
            raise ValueError(f"{experiment} has no candidate {candidate}.")
        if (result := found["summary"]["arms"][candidate]["result"]) != "better":
            raise ValueError(f"{candidate} was not better than today. The result was: {result}.")
        content, service = found["candidates"][candidate], self.service
        link = {"experiment": experiment, "candidate": candidate}
        if found["kind"] == "method":
            return service._propose_change({**service.methods.content(found["subject"], content), "reason": _reason(reason), **link}, author)
        if found["kind"] == "configuration":
            number = sum(p["kind"] == "configuration" for p in service.proposals()) + 1
            return service._propose_change({"kind": "configuration", "title": f"Change the settings (change {number})", "config": content, "signature": f"configuration:{number}", "reason": _reason(reason), "approval_level": 3, **link}, author)
        tests = self._benchmark(found["subject"], self._trust())["tests"]
        if found["base"]:
            return service.skills.modify(content, reason, tests, evidence, author=author, link=link)
        return service.skills.create(content, tests, reason, evidence or [], author=author, link=link)

    def check_link(self, content: dict[str, Any], trust: dict[str, dict[str, Any]]) -> None:
        """A proposal may name only an experiment that really favoured this exact text over what is in use now."""
        found = self.read(content["experiment"])
        arm = found["summary"]["arms"].get(content["candidate"], {})
        proposed = content.get({"skill": "text", "method": "code"}.get(content["kind"], "config"))
        if not found["intact"] or found["kind"] != content["kind"] or found["subject"] != content.get({"skill": "skill", "method": "slot"}.get(content["kind"], ""), "settings") or arm.get("result") != "better" or found["candidates"].get(content["candidate"]) != proposed:
            raise ValueError("The experiment does not support this exact text.")
        if content["kind"] == "skill":
            current, benchmark = active_versions(trust).get(content["skill"]), active_benchmarks(trust).get(content["skill"])
            same = found["base"] == (current["proposal"] if current else None) and benchmark is not None and benchmark["content_hash"] == found["benchmark"]["content_hash"]
        elif content["kind"] == "method":
            method, history = active_methods(trust).get(content["slot"]), active_history(trust)
            same = found["base"] == (method["proposal"] if method else None) and history is not None and history["content_hash"] == found["history"]["content_hash"] and found["config"] == self.service._config_from(trust)
        else:
            same = found["base"] == self.service._config_from(trust)
        if not same:
            raise ValueError("What is in use, or what it was judged by, changed since the experiment. Run it again.")

    # After approval

    @traced
    def effects(self, only: str | None = None) -> list[dict[str, Any]]:
        """Sessions before and after each approved change, newest first. Different tasks, so a sign and not a proof."""
        trust = self._trust()
        if only and only not in trust:
            raise ValueError(f"{only} was not decided yet, so it has no effect to measure.")
        approved = sorted((t["at"], pid, t["content"]) for pid, t in trust.items() if t["status"] == "approved" and t["content"]["kind"] in FOLLOWED)
        if only and only not in {pid for _, pid, _ in approved}:
            raise ValueError(f"{only} is not in use, or approving it changed nothing by itself.")
        with self.service.connect() as conn:
            sessions = conn.execute("SELECT task_id, host, started_at, metrics FROM sessions ORDER BY started_at").fetchall()
            evidence = self.service._evidence(conn)
        by_id = {e.id: e.signature for e in evidence}
        hit: dict[str, set[str]] = {}
        for item in evidence:
            hit.setdefault(item.signature, set()).add(item.task_id)
        result = []
        for at, pid, content in approved:
            if only not in (None, pid):
                continue
            name = content.get("skill") or content.get("server")
            line = [(a, c) for a, _, c in approved if c["kind"] == content["kind"] and name and (c.get("skill") or c.get("server")) == name]
            cited = content["evidence"] or next((c["evidence"] for _, c in line if c["evidence"]), [])
            signatures = {by_id[e] for e in cited if e in by_id}
            until = next((a[:19] for a, _ in line if a > at), "9999")
            hosts = content.get("hosts") or ["pi"]  # Skills, notes and settings reach Pi only.
            mine = [s for s in sessions if s["host"] in hosts]
            groups = {"before": [s for s in mine if s["started_at"][:19] < at[:19]], "after": [s for s in mine if at[:19] <= s["started_at"][:19] < until]}
            tasks = set().union(*(hit[s] for s in signatures)) if signatures else set()
            sides = {side: summarize(s["metrics"] for s in group) for side, group in groups.items()}
            counts = {side: {"sessions": len(group), "with_the_failure": sum(s["task_id"] in tasks for s in group)} for side, group in groups.items()}
            result.append({
                "proposal": pid,
                "title": content["title"],
                "kind": content["kind"],
                "approved_at": at,
                "replaced": until != "9999",
                "failure": sorted(signatures),
                "counts": counts,
                "metrics": sides,
                "verdict": judge_effect(counts["before"], counts["after"]) if signatures else "no failure to follow",
            })  # fmt: skip
        return result[::-1]

    @traced
    def report(self, limit: int = 50) -> dict[str, Any]:
        """How sessions went by month and host, what each approved change did, and the experiments."""
        with self.service.connect() as conn:
            rows = conn.execute("SELECT host, substr(started_at, 1, 7) AS month, metrics FROM sessions ORDER BY 2 DESC, 1").fetchall()
        groups: dict[tuple[str, str], list[dict[str, Any]]] = {}
        for row in rows:
            groups.setdefault((row["month"], row["host"]), []).append(row["metrics"])
        effects = self.effects()
        return {
            "months": [{"month": month, "host": host, **seen} for (month, host), metrics in groups.items() if (seen := summarize(metrics))["sessions"]],
            "effects": effects,
            "regressions": [e["proposal"] for e in effects if e["verdict"] == "worse" and not e["replaced"]],
            "experiments": self.list(limit),
            "benchmarks": self.benchmarks(),
            "methods": self.service.methods.active(),
            "history": self.service.methods.history(),
        }
