"""Replace parts of the framework itself. A method is tried on a signed history, and its choices are always checked outside its container."""

from __future__ import annotations

import fcntl
import json
import threading
from datetime import UTC, datetime, timedelta
from typing import TYPE_CHECKING, Any

import psycopg

from aef.core.evaluation.rules import TODAY, check_labels
from aef.core.memory.embed import embedder
from aef.core.meta.cases import build_cases, built_in, make_case
from aef.core.meta.rules import SLOTS, active_history, active_methods, check_code, check_slot, judge_methods, next_history, next_method
from aef.core.redact import redact
from aef.core.reflection.engine import find_problems
from aef.runner import answer_all
from aef.schemas import Evidence, digest
from aef.telemetry import traced

if TYPE_CHECKING:
    from aef.service import Service

MIN_SESSIONS = 10
NOTHING = 'It never picked a known failure. Return values of p["signature"] for p in case["problems"].'
LIVE_SECONDS = 2.5  # Pi waits 5 seconds for notes, and the built-in way must still fit after this.


class Methods:
    def __init__(self, service: Service) -> None:
        self.service = service
        self.status_file = service.home / "methods.json"

    # The history: a fixed set of sessions, signed before any method is judged on it.

    def _sessions(self, conn: psycopg.Connection[dict[str, Any]], only: list[str] | None = None) -> list[dict[str, Any]]:
        rows = conn.execute(
            """SELECT DISTINCT ON (m.key) m.id, s.task_id, s.host, s.started_at, m.title, m.embedding FROM memories m JOIN sessions s ON m.key = 'session:' || s.task_id
               WHERE m.embedder = %s AND (%s::text[] IS NULL OR s.task_id = ANY(%s)) ORDER BY m.key, m.seq DESC""",
            [embedder().name, only, only],
        ).fetchall()
        return [{"id": r["id"], "task_id": r["task_id"], "host": r["host"], "started_at": r["started_at"], "prompt": r["title"], "vector": r["embedding"].to_list()} for r in rows]

    @staticmethod
    def _fingerprint(sessions: list[dict[str, Any]], evidence: list[Evidence]) -> str:
        tasks = {s["task_id"] for s in sessions}
        return digest([sorted([s["task_id"], s["host"], s["started_at"], s["prompt"]] for s in sessions), sorted([e.id, e.task_id, e.signature, e.noise] for e in evidence if e.task_id in tasks)])

    @traced
    def propose_history(self, reason: str, author: str = "agent") -> str:
        from aef.experiments import _reason

        # A session of today may still be going on, and then its failures would change later.
        before = (datetime.now(UTC) - timedelta(days=1)).isoformat()
        with self.service.connect() as conn:
            version = next_history(self.service.trust(conn))
            sessions = [s for s in self._sessions(conn) if s["started_at"][:19] < before[:19]]
            evidence = self.service._evidence(conn)
        if len(sessions) < MIN_SESSIONS:
            raise ValueError(f"Too little to judge on: {len(sessions)} sessions older than a day, and {MIN_SESSIONS} are needed.")
        dates = sorted(s["started_at"] for s in sessions)
        content = {"kind": "history", "subject": f"history:{version}", "history_version": version, "title": f"Judge methods on {len(sessions)} past sessions", "reason": _reason(reason), "sessions": sorted(s["task_id"] for s in sessions), "first": dates[0], "last": dates[-1], "fingerprint": self._fingerprint(sessions, evidence)}
        return self.service._propose_change(content, author)

    def history(self) -> dict[str, Any] | None:
        with self.service.connect() as conn:
            found = active_history(self.service.trust(conn))
        return {"proposal": found["proposal"], "version": found["history_version"], "sessions": len(found["sessions"]), "first": found["first"], "last": found["last"]} if found else None

    def check_history(self, conn: psycopg.Connection[dict[str, Any]], content: dict[str, Any], trust: dict[str, dict[str, Any]]) -> None:
        if content["history_version"] != next_history(trust):
            raise ValueError("Another history was decided first. Propose this again.")
        self._load_history(conn, content)

    def _load_history(self, conn: psycopg.Connection[dict[str, Any]], history: dict[str, Any]) -> tuple[list[dict[str, Any]], list[Evidence]]:
        sessions, tasks = self._sessions(conn, history["sessions"]), set(history["sessions"])
        evidence = [e for e in self.service._evidence(conn) if e.task_id in tasks]
        if len(sessions) < MIN_SESSIONS or self._fingerprint(sessions, evidence) != history["fingerprint"]:
            raise ValueError("The recorded sessions of this history changed. Propose a new history.")
        return sessions, evidence

    # Trying methods

    @traced
    def run(self, slot: str, candidates: dict[str, str]) -> dict[str, Any]:
        """Ask every candidate what it would have chosen at the start of each past session, and compare with what then happened. Free: no model is used."""
        check_slot(slot)
        check_labels(list(candidates))
        for code in candidates.values():
            check_code(code)
        service = self.service
        with service.connect() as conn:
            trust = service.trust(conn)
            history, current, config = active_history(trust), active_methods(trust).get(slot), service._config_from(trust)
            if history is None:
                raise ValueError("No history is signed yet. Propose one first. The owner signs it before any method is judged.")
            sessions, evidence = self._load_history(conn, history)
        texts = [*candidates.values(), *([current["code"]] if current else [])]
        if len(set(texts)) != len(texts):
            raise ValueError("Two candidates are the same, or one is the method in use.")
        cases = build_cases(slot, sessions, evidence, config, embedder().embed)
        if len(cases) < 4:
            raise ValueError("Too few of these sessions came after a recurring problem was known.")
        answers, failed = {}, {}
        # pi-lens-ignore: unchecked-throwing-call-python, python-path-traversal -- a fixed name in AEF's own folder. If that cannot be written, the error must show
        with open(service.home / ".trial.lock", "w") as lock:
            try:
                fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
            except BlockingIOError:
                raise ValueError("Another test is running. Wait for it to end.") from None
            for label, code in {TODAY: current["code"] if current else None, **candidates}.items():
                if code is None:
                    answers[label] = [built_in(slot, case) for case in cases]
                    continue
                answers[label], problem = answer_all(code, cases, 30)
                if problem:
                    failed[label] = problem
                elif not any(answers[label]):
                    failed[label] = NOTHING
        if TODAY in failed and failed[TODAY] != NOTHING:
            raise ValueError(f"The method in use could not finish, so there is nothing to compare with. {failed[TODAY]}")
        record = {
            "kind": "method",
            "subject": slot,
            "history": {"proposal": history["proposal"], "version": history["history_version"], "content_hash": history["content_hash"]},
            "base": current["proposal"] if current else None,
            "config": config,
            "embedder": embedder().name,
            "candidates": candidates,
            "summary": judge_methods(cases, answers, failed),
        }
        return service.experiments._keep(record, {f"{label}.py": code for label, code in candidates.items()})

    def tries(self, method: dict[str, Any]) -> int:
        """How many candidates were tried for this on the same history. The more there are, the likelier one wins by luck."""
        history = self.service.experiments.read(method["experiment"])["history"]["content_hash"]
        with self.service.connect() as conn:
            rows = conn.execute("SELECT record->'candidates' AS candidates FROM experiments WHERE kind = 'method' AND subject = %s AND record->'history'->>'content_hash' = %s", [method["slot"], history]).fetchall()
        return len({code for row in rows for code in row["candidates"].values()})

    def content(self, slot: str, code: str) -> dict[str, Any]:
        with self.service.connect() as conn:
            version = next_method(slot, self.service.trust(conn))
        return {"kind": "method", "subject": f"method:{slot}:{version}", "slot": slot, "method_version": version, "title": f"New way to choose: {SLOTS[slot].lower()}", "code": code, "approval_level": 3}

    # Using methods

    def active(self) -> list[dict[str, Any]]:
        """The way in use for each slot. `problem` is set when the method failed last time and the built-in way stepped in."""
        with self.service.connect() as conn:
            found = active_methods(self.service.trust(conn))
        status = self._status()
        return [{"slot": slot, "about": about, "version": found[slot]["method_version"] if slot in found else 0, "proposal": found[slot]["proposal"] if slot in found else None, "problem": status.get(slot, "") if slot in found else ""} for slot, about in SLOTS.items()]

    def _status(self) -> dict[str, str]:
        try:
            found = json.loads(self.status_file.read_text())
        except (OSError, ValueError):
            return {}
        return {k: str(v)[:300] for k, v in found.items()} if isinstance(found, dict) else {}

    def _note(self, slot: str, problem: str) -> None:
        status = self._status()
        if status.get(slot, "") != problem:
            self.status_file.write_text(json.dumps(status | {slot: problem}))

    def _ask(self, slot: str, code: str, case: dict[str, Any]) -> list[str] | None:
        """The method's checked answer, or None when it did not work in time. It never raises and never waits longer."""
        result: list[tuple[list[list[str]], str]] = []

        def work() -> None:
            try:
                result.append(answer_all(code, [case], LIVE_SECONDS))
            except Exception as error:  # Docker may be off or missing. The built-in way then does the job.
                result.append(([], str(error)[:200]))

        # pi-lens-ignore: python-thread-global-write -- the list is read only after the join below, and a late answer is dropped
        thread = threading.Thread(target=work, daemon=True)
        thread.start()
        thread.join(LIVE_SECONDS + 0.3)
        answers, problem = result[0] if result else ([], "It took too long.")
        self._note(slot, problem)
        return None if problem else answers[0]

    def recall(self, conn: psycopg.Connection[dict[str, Any]], trust: dict[str, dict[str, Any]], config: dict[str, Any], prompt: str, host: str | None) -> list[str] | None:
        """Signatures to warn about, or None to use the built-in way."""
        method = active_methods(trust).get("recall")
        if not method:
            return None
        hidden = self.service._hidden_from(trust)
        gone = {r["key"].removeprefix("problem:") for r in conn.execute("SELECT key FROM memories WHERE id = ANY(%s) AND key LIKE 'problem:%%'", [list(hidden)])}
        sessions = [s for s in self._sessions(conn) if s["id"] not in hidden]
        evidence = [e for e in self.service._evidence(conn) if e.signature not in gone]
        prompt = redact(" ".join(prompt.split()))[:160]
        now = {"started_at": datetime.now(UTC).isoformat(), "host": host or "any", "prompt": prompt, "vector": embedder().embed([prompt])[0]}
        case = make_case("recall", now, sessions, evidence, config, embedder().embed)
        return self._ask("recall", method["code"], case) if case else []

    def first(self) -> list[str]:
        """Signatures of the problems to put first, by the method in use. Empty without one: the usual order then stands."""
        with self.service.connect() as conn:
            trust = self.service.trust(conn)
            method, config = active_methods(trust).get("gaps"), self.service._config_from(trust)
            evidence = self.service._evidence(conn) if method else []
        if not method:
            return []
        case = make_case("gaps", {"started_at": datetime.now(UTC).isoformat(), "host": "any", "prompt": "", "vector": []}, [], evidence, config, embedder().embed)
        return (self._ask("gaps", method["code"], case) or []) if case else []

    def gaps(self) -> list[dict[str, Any]]:
        """Recurring problems, those the method in use puts first at the top."""
        with self.service.connect() as conn:
            config = self.service._config_from(self.service.trust(conn))
            found = [p for p in find_problems(self.service._evidence(conn), config["min_tasks"]) if p["recurring"]]
        rank = {signature: place for place, signature in enumerate(self.first())}
        return sorted(found, key=lambda p: rank.get(p["signature"], len(rank)))
