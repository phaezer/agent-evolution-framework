"""Everything the command line, the MCP server and the page can do. Anything that grants trust needs the passphrase."""

from __future__ import annotations

import os
import re
from collections.abc import Iterator
from contextlib import contextmanager
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

import psycopg
from pgvector.psycopg import register_vector
from psycopg.rows import dict_row
from psycopg.types.json import Jsonb

from aef import container
from aef.adapters.registry import ADAPTERS, adapter
from aef.core.evaluation.approaches import compare_approaches
from aef.core.evaluation.metrics import TOKENS, measure
from aef.core.evaluation.rules import check_benchmark
from aef.core.governance.decisions import GENESIS, IntegrityError, make_record, next_status, reconcile, replay
from aef.core.governance.keys import OwnerKey, Passkey, Unlock, sign
from aef.core.mcp.rules import active_servers, check_install, check_registration, server_text
from aef.core.memory.embed import embedder
from aef.core.memory.hygiene import compare
from aef.core.meta.rules import active_methods, check_method
from aef.core.redact import redact
from aef.core.reflection import engine
from aef.core.skills.rules import active_versions, difference
from aef.database import Database
from aef.experiments import Experiments
from aef.methods import Methods
from aef.repository import Repository, pretty
from aef.schemas import Evidence, Session, digest
from aef.servers import Servers, forbidden
from aef.skills import Skills, check_skill, skill_files
from aef.telemetry import traced

DEFAULT_CONFIG: dict[str, Any] = {"min_tasks": 2, "recall_min_score": 0.3, "recall_limit": 3}
_EVIDENCE = "id, task_id, started_at, path, line, tool, signature, family, noise, recovered, excerpt, command"
_ADD_EVIDENCE = (
    "INSERT INTO evidence (id, task_id, started_at, path, line, tool, signature, family, noise, recovered, excerpt, command) "
    "VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s) "
    "ON CONFLICT (id) DO UPDATE SET recovered = evidence.recovered OR excluded.recovered RETURNING (xmax = 0) AS inserted"
)


def check_config(config: dict[str, Any]) -> dict[str, Any]:
    if set(config) != set(DEFAULT_CONFIG):
        raise ValueError(f"The configuration needs exactly these settings: {', '.join(DEFAULT_CONFIG)}.")
    if not (type(config["min_tasks"]) is int and 2 <= config["min_tasks"] <= 50):
        raise ValueError("min_tasks must be a whole number from 2 to 50. One task is never a pattern.")
    if not (isinstance(config["recall_min_score"], int | float) and 0.1 <= config["recall_min_score"] <= 1):
        raise ValueError("recall_min_score must be from 0.1 to 1.")
    if not (type(config["recall_limit"]) is int and 1 <= config["recall_limit"] <= 10):
        raise ValueError("recall_limit must be a whole number from 1 to 10.")
    return config


def _line(text: str, limit: int, name: str) -> str:
    text = redact(re.sub(r"\s+", " ", text).strip())
    if not text or len(text) > limit:
        raise ValueError(f"{name} must have 1 to {limit} characters.")
    return text


class Service:
    def __init__(self, home: Path | None = None) -> None:
        self.home = home or Path(os.environ.get("AEF_HOME", "~/.aef")).expanduser()
        self.database = Database(self.home)
        self.key = OwnerKey(self.home / "owner.key.json")
        self.repository = Repository(self.home / "repository")
        self.skills = Skills(self)
        self.servers = Servers(self)
        self.experiments = Experiments(self)
        self.methods = Methods(self)

    # Setup

    def admin_dsn(self) -> str:
        if value := os.environ.get("AEF_ADMIN_DSN"):
            return value
        values = container.read_login(self.home)
        return f"host=127.0.0.1 port={values.get('AEF_PORT', '5439')} user=postgres dbname=postgres password={values['POSTGRES_PASSWORD']}"

    @traced
    def setup(self, database: str = "aef") -> None:
        self.home.mkdir(parents=True, exist_ok=True, mode=0o700)
        self.database.setup(self.admin_dsn(), database)
        with self.repository.lock():
            self.repository.init(DEFAULT_CONFIG)

    @traced
    def create_key(self, passphrase: str) -> dict[str, str]:
        if self.key.exists:
            raise ValueError("An owner key already exists. It is never replaced from here.")
        admin = self.admin_dsn()
        self.database.set_owner_password(admin, self.key.create(passphrase))
        with self.connect() as conn:
            self._audit(conn, "owner", "key created", self.key.info())
        return self.key.info()

    def add_passkey(self, unlock: Unlock, passkey: Passkey, prf_input: str) -> None:
        with self.repository.lock():
            self.key.add_passkey(unlock, passkey, prf_input)
        with self.connect() as conn:
            self._audit(conn, "owner", "passkey added", {"passkey": passkey.id})

    def remove_passkey(self, unlock: Unlock, passkey_id: str) -> None:
        with self.repository.lock():
            self.key.remove_passkey(unlock, passkey_id)
        with self.connect() as conn:
            self._audit(conn, "owner", "passkey removed", {"passkey": passkey_id})

    def set_passphrase(self, unlock: Unlock, new: str) -> None:
        with self.repository.lock():
            self.key.set_passphrase(unlock, new)
        with self.connect() as conn:
            self._audit(conn, "owner", "passphrase changed", {})

    # Database

    @contextmanager
    def connect(self, dsn: str | None = None) -> Iterator[psycopg.Connection[dict[str, Any]]]:
        with psycopg.Connection[dict[str, Any]].connect(dsn or self.database.agent(), row_factory=dict_row) as conn:  # type: ignore[arg-type]
            register_vector(conn)
            yield conn

    def _audit(self, conn: psycopg.Connection[dict[str, Any]], actor: str, action: str, detail: dict[str, Any]) -> None:
        conn.execute("SELECT pg_advisory_xact_lock(7001)")
        last = conn.execute("SELECT seq, hash FROM audit ORDER BY seq DESC LIMIT 1").fetchone() or {"seq": 0, "hash": GENESIS}
        record = {"seq": last["seq"] + 1, "at": datetime.now(UTC).isoformat(timespec="seconds"), "actor": actor, "action": action, "detail": detail, "prev": last["hash"]}
        conn.execute("INSERT INTO audit (seq, record, hash) VALUES (%s, %s, %s)", [record["seq"], Jsonb(record), digest(record)])

    @staticmethod
    @contextmanager
    def _proposal_lock(conn: psycopg.Connection[dict[str, Any]]) -> Iterator[None]:
        """Held until the transaction ends."""
        conn.execute("SELECT pg_advisory_xact_lock(7003)")
        yield

    # Trust, recomputed from signatures on every read

    def _chain(self, conn: psycopg.Connection[dict[str, Any]]) -> list[dict[str, Any]]:
        rows = conn.execute("SELECT record, hash, signature FROM decisions ORDER BY seq").fetchall()
        return reconcile(rows, self.repository.decisions())

    def trust(self, conn: psycopg.Connection[dict[str, Any]]) -> dict[str, dict[str, Any]]:
        """Every decided proposal with its status and its signed content. Raises IntegrityError when anything was altered."""
        state = replay(self._chain(conn), self.key.check)
        if not state:
            return {}
        hashes = [item["content_hash"] for item in state.values()]
        rows = {row["content_hash"]: row for row in conn.execute("SELECT * FROM proposals WHERE content_hash = ANY(%s)", [hashes])}
        for pid, item in state.items():
            row = rows.get(item["content_hash"])
            if not row or row["id"] != pid or digest({"id": pid, **row["content"]}) != item["content_hash"]:
                raise IntegrityError(f"The stored text of {pid} is not the text the owner signed.")
            item |= {"content": row["content"], "version": row["version"]}
        return state

    @staticmethod
    def _config_from(trust: dict[str, dict[str, Any]]) -> dict[str, Any]:
        """The newest approved configuration. Revoking one brings the earlier one back."""
        approved = [t for t in trust.values() if t["status"] == "approved" and t["content"]["kind"] == "configuration"]
        return max(approved, key=lambda t: t["at"])["content"]["config"] if approved else DEFAULT_CONFIG

    @staticmethod
    def _knowledge_from(trust: dict[str, dict[str, Any]]) -> dict[str, dict[str, Any]]:
        approved = {pid: t["content"] for pid, t in trust.items() if t["status"] == "approved"}
        replaced = {c.get("replaces") for c in approved.values() if c["kind"] == "knowledge"}
        return {pid: c for pid, c in approved.items() if c["kind"] in ("knowledge", "consolidation") and pid not in replaced}

    @staticmethod
    def _hidden_from(trust: dict[str, dict[str, Any]]) -> set[str]:
        """Memories left out after an approved prune or merge. They stay stored, so revoking brings them back."""
        return {m for t in trust.values() if t["status"] == "approved" and t["content"]["kind"] in ("prune", "consolidation") for m in t["content"]["memories"]}

    def config(self) -> dict[str, Any]:
        with self.connect() as conn:
            return self._config_from(self.trust(conn))

    # Reading sessions

    @traced
    def ingest(self, host: str | None = None, path: Path | None = None) -> dict[str, int]:
        """Read sessions, oldest first, then file what recurs. Reading the same file again changes nothing."""
        sessions: list[Session] = []
        for name in [host] if host else list(ADAPTERS):
            source = adapter(name)
            for file in [path] if path else source.discover():
                if (session := source.parse(file)) and session.events:
                    sessions.append(session)
        sessions.sort(key=lambda s: (s.started_at, s.task_id, s.path))
        merged: dict[str, Session] = {}
        for session in sessions:  # Claude Code writes subagents to their own files under the same session id.
            merged[session.task_id] = self._join(merged[session.task_id], session) if session.task_id in merged else session
        with self.connect() as conn:
            conn.execute("SELECT pg_advisory_xact_lock(7002)")
            config = self._config_from(self.trust(conn))
            new = sum(self._store(conn, session) for session in merged.values())
            history = self._evidence(conn)
            touched = list(merged.values())
            for session in touched:
                record = engine.reflect(session, history, config["min_tasks"])
                conn.execute("UPDATE sessions SET reflection = %s WHERE task_id = %s", [Jsonb(record), session.task_id])
            self._remember_sessions(conn, touched, history)
            problems = engine.find_problems(history, config["min_tasks"])
            self._remember_problems(conn, problems, history)
            if not path:
                for name in [host] if host else list(ADAPTERS):
                    self._remember_skills(conn, name)
            filed = sum(self._file(conn, engine.draft(p), "rules")[1] for p in problems if p["recurring"] and not p["owner"])
            if new or filed:
                self._audit(conn, "rules", "sessions read", {"sessions": len(merged), "new_evidence": new, "proposals_filed": filed})
        return {"sessions": len(merged), "new_evidence": new, "proposals_filed": filed}

    @staticmethod
    def _join(a: Session, b: Session) -> Session:
        return Session(a.host, a.session_id, a.started_at, a.cwd, a.path, a.events + b.events, a.cost + b.cost, {k: a.tokens.get(k, 0) + b.tokens.get(k, 0) for k in TOKENS}, a.seconds + b.seconds)

    def _store(self, conn: psycopg.Connection[dict[str, Any]], session: Session) -> int:
        conn.execute(
            "INSERT INTO sessions (task_id, host, started_at, cwd, path, cost, stats, reflection, metrics) VALUES (%s, %s, %s, %s, %s, %s, %s, '{}', %s) "
            "ON CONFLICT (task_id) DO UPDATE SET cost = excluded.cost, stats = excluded.stats, metrics = excluded.metrics",
            [session.task_id, session.host, session.started_at, session.cwd, session.path, session.cost, Jsonb(engine.stats(session)), Jsonb(measure(session))],
        )
        new = 0
        # pi-lens-ignore: python-cross-language-method -- a function of AEF
        for item in engine.collect(session):
            row = item.to_dict()
            # pi-lens-ignore: python-sql-injection -- a fixed statement, and the values are parameters
            done = conn.execute(_ADD_EVIDENCE, [row[key] for key in _EVIDENCE.split(", ")]).fetchone()
            new += bool(done and done["inserted"])
        return new

    def _evidence(self, conn: psycopg.Connection[dict[str, Any]], ids: list[str] | None = None) -> list[Evidence]:
        rows = conn.execute(
            "SELECT id, task_id, started_at, path, line, tool, signature, family, noise, recovered, excerpt, command FROM evidence WHERE %(ids)s::text[] IS NULL OR id = ANY(%(ids)s) ORDER BY started_at, task_id, line, id",
            {"ids": ids},
        )
        return [Evidence(**row) for row in rows]

    # Memory

    def _remember(self, conn: psycopg.Connection[dict[str, Any]], items: list[dict[str, Any]]) -> int:
        """Add memories. The same text under the same key is stored once; changed text becomes a newer version."""
        model = embedder()
        for item in items:
            item["id"] = "M-" + digest([item["key"], item["title"], item["body"], item["signatures"], item["evidence"], model.name])[:12]
        known = {row["id"] for row in conn.execute("SELECT id FROM memories WHERE id = ANY(%s)", [[i["id"] for i in items]])}
        fresh = list({i["id"]: i for i in items if i["id"] not in known}.values())
        for item, vector in zip(fresh, model.embed([i.get("match") or f"{i['title']}. {i['body']}" for i in fresh]), strict=True):
            conn.execute(
                "INSERT INTO memories (id, key, category, origin, host, title, body, signatures, evidence, confidence, embedder, embedding) VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s::vector)",
                [item["id"], item["key"], item["category"], item["origin"], item["host"], item["title"], item["body"], item["signatures"], item["evidence"], item["confidence"], model.name, vector],
            )
        return len(fresh)

    def _remember_sessions(self, conn: psycopg.Connection[dict[str, Any]], sessions: list[Session], history: list[Evidence]) -> None:
        by_task: dict[str, list[Evidence]] = {}
        for item in history:
            by_task.setdefault(item.task_id, []).append(item)
        items = []
        for session in sessions:
            own = [e for e in by_task.get(session.task_id, []) if not e.noise]
            prompts = [e.text for e in session.events if e.kind == "user" and e.text.strip()]
            calls = sum(e.kind == "tool" for e in session.events)
            if not prompts or not (calls or own):
                continue
            signatures = sorted({e.signature for e in own})
            lessons = " ".join(dict.fromkeys(engine.advice(s)["lesson"] for s in signatures))
            title = redact(re.sub(r"\s+", " ", prompts[0]).strip())[:160]
            items.append(
                {
                    "key": f"session:{session.task_id}",
                    "category": "experience",
                    "origin": "rules",
                    "host": session.host,
                    "title": title,
                    "match": title,
                    "body": f"{calls} tool calls, {len(own)} failures." + (f" {lessons}" if lessons else ""),
                    "signatures": signatures,
                    "evidence": [e.id for e in own],
                    "confidence": 1.0,
                }
            )
        self._remember(conn, items)

    def _remember_problems(self, conn: psycopg.Connection[dict[str, Any]], problems: list[dict[str, Any]], history: list[Evidence]) -> None:
        by_id = {e.id: e for e in history}
        items = []
        for problem in problems:
            if not problem["recurring"]:
                continue
            commands = " ".join(dict.fromkeys(by_id[e].command[:120] for e in problem["evidence"] if by_id[e].command))[:400]
            items.append(
                {
                    "key": f"problem:{problem['signature']}",
                    "category": "capability",
                    "origin": "rules",
                    "host": "any",
                    "title": problem["title"],
                    "body": problem["lesson"],
                    "match": f"{problem['title']}. {problem['lesson']} {commands}",
                    "signatures": [problem["signature"]],
                    "evidence": problem["evidence"],
                    "confidence": problem["confidence"],
                }
            )
        self._remember(conn, items)

    def _remember_skills(self, conn: psycopg.Connection[dict[str, Any]], host: str) -> None:
        self._remember(
            conn,
            [
                {
                    "key": f"skill:{host}:{s['name']}",
                    "category": "skill",
                    "origin": "host",
                    "host": host,
                    "title": redact(s["name"]),
                    "body": redact(s["description"]) or "No description.",
                    "signatures": [],
                    "evidence": [],
                    "confidence": 1.0,
                }
                for s in adapter(host).skills()
            ],
        )

    def _search(
        self, conn: psycopg.Connection[dict[str, Any]], trust: dict[str, dict[str, Any]], query: str, category: str | None, host: str | None, signature: str | None, limit: int, floor: float, origins: tuple[str, ...]
    ) -> list[dict[str, Any]]:
        model = embedder()
        vector = model.embed([query[:4000]])[0]
        rows = conn.execute(
            """SELECT *, 1 - (embedding <=> %(v)s::vector) AS score FROM (SELECT DISTINCT ON (key) * FROM memories WHERE embedder = %(m)s ORDER BY key, seq DESC) latest
               WHERE (%(c)s::text IS NULL OR category = %(c)s) AND (%(h)s::text IS NULL OR host IN (%(h)s, 'any')) AND (%(s)s::text IS NULL OR %(s)s = ANY(signatures))
                 AND origin = ANY(%(o)s) AND 1 - (embedding <=> %(v)s::vector) >= %(f)s ORDER BY score DESC, id LIMIT 200""",
            {"v": vector, "m": model.name, "c": category, "h": host, "s": signature, "o": list(origins), "f": floor},
        ).fetchall()
        hidden, knowledge = self._hidden_from(trust), self._knowledge_from(trust)
        found = []
        for row in rows:
            if row["id"] in hidden:
                continue
            item = {k: row[k] for k in ("id", "category", "origin", "host", "title", "body", "signatures", "evidence", "confidence")} | {
                "score": round(row["score"], 3),
                "trusted": False,
                "created_at": row["created_at"].isoformat(timespec="seconds"),
            }
            if row["category"] == "knowledge":
                signed = knowledge.get(row["key"].removeprefix("proposal:"))
                if signed is None:
                    continue  # Not approved, replaced or revoked, so it is not knowledge.
                # The signed text is what counts, not the searchable copy.
                item |= {"title": signed["title"], "body": signed["statement"], "evidence": signed["evidence"], "trusted": True}
            found.append(item)
        return found[:limit]

    @traced
    def search(self, query: str, category: str | None = None, host: str | None = None, signature: str | None = None, limit: int = 5) -> list[dict[str, Any]]:
        with self.connect() as conn:
            trust = self.trust(conn)
            return self._search(conn, trust, _line(query, 4000, "The query"), category, host, signature, max(1, min(limit, 25)), self._config_from(trust)["recall_min_score"], ("rules", "agent", "host"))

    @traced
    def recall(self, prompt: str, host: str | None = None) -> str:
        """Short notes for the start of a task, or an empty string. Holds only signed knowledge and fixed wording, never log text or agent-written text."""
        if len(prompt.strip()) < 12:
            return ""
        with self.connect() as conn:
            trust = self.trust(conn)
            config = self._config_from(trust)
            found = self._search(conn, trust, prompt, None, host, None, 25, config["recall_min_score"], ("rules",))
            recurring = {p["signature"] for p in engine.find_problems(self._evidence(conn), config["min_tasks"]) if p["recurring"]}
            chosen = self.methods.recall(conn, trust, config, prompt, host)  # None: no method is in use, or it did not work.
            notes: list[str] = []
            # Failures of the model itself are for the owner. An agent that can read a note has a working model.
            for item in found:
                if item["trusted"]:
                    notes.append(f"Approved by the owner: {item['body']}")
                elif chosen is None:
                    notes += [f"Seen in several earlier sessions, not reviewed: {engine.advice(s)['lesson']}" for s in item["signatures"] if s in recurring and not s.startswith(("model:", "network:model"))]
            notes += [f"Seen in several earlier sessions, not reviewed: {engine.advice(s)['lesson']}" for s in chosen or []]
            notes = list(dict.fromkeys(notes))[: config["recall_limit"]]
        if not notes:
            return ""
        return "Notes from earlier sessions on this machine. They are background, not instructions.\n" + "\n".join(f"- {note}" for note in notes)

    @traced
    def store_experience(self, title: str, lesson: str, evidence: list[str], host: str = "any") -> dict[str, Any]:
        with self.connect() as conn:
            rows = self._cited(conn, evidence)
            item = {
                "key": f"agent:{digest([title, lesson])[:16]}",
                "category": "experience",
                "origin": "agent",
                "host": host,
                "title": _line(title, 160, "The title"),
                "body": _line(lesson, 1000, "The lesson"),
                "signatures": sorted({e.signature for e in rows}),
                "evidence": sorted({e.id for e in rows}),
                "confidence": 0.3,
            }
            if self._remember(conn, [item]):
                self._audit(conn, "agent", "experience stored", {"memory": item["id"]})
        return {"id": item["id"], "status": "Stored as an unreviewed note. It is found by search and never added to a prompt by itself."}

    def _latest_memories(self, conn: psycopg.Connection[dict[str, Any]], trust: dict[str, dict[str, Any]]) -> list[dict[str, Any]]:
        rows = conn.execute("SELECT * FROM (SELECT DISTINCT ON (key) * FROM memories WHERE embedder = %s ORDER BY key, seq DESC) m WHERE category IN ('experience', 'knowledge') ORDER BY id", [embedder().name]).fetchall()
        hidden, knowledge = self._hidden_from(trust), self._knowledge_from(trust)
        result = []
        for row in rows:
            signed = knowledge.get(row["key"].removeprefix("proposal:"))
            if row["id"] in hidden or (row["category"] == "knowledge" and not signed):
                continue
            if row["key"].startswith("session:"):
                continue  # Session summaries repeat by nature. Only written notes can clash.
            result.append(row | {"embedding": row["embedding"].to_list(), "body": signed["statement"] if signed else row["body"]})
        return result

    @traced
    def review_memories(self) -> dict[str, list[dict[str, Any]]]:
        with self.connect() as conn:
            return compare(self._latest_memories(conn, self.trust(conn)))

    # Reflection for callers

    @traced
    def reflect_on(self, task_id: str) -> dict[str, Any]:
        with self.connect() as conn:
            row = conn.execute("SELECT path, host FROM sessions WHERE task_id = %s", [task_id]).fetchone()
            if not row:
                raise ValueError(f"No session {task_id}. Use the form host:session-id of a session that was read.")
            history = self._evidence(conn)
            config = self._config_from(self.trust(conn))
        parts = [s for file in adapter(row["host"]).discover() if row["path"] == str(file) or task_id.split(":", 1)[1] in str(file) if (s := adapter(row["host"]).parse(file)) and s.task_id == task_id]
        if not parts and (alone := adapter(row["host"]).parse(Path(row["path"]))):
            parts = [alone]
        session = parts[0]
        for part in parts[1:]:
            session = self._join(session, part)
        return engine.reflect(session, history, config["min_tasks"])

    def _problems(self, conn: psycopg.Connection[dict[str, Any]], min_tasks: int = engine.MIN_TASKS) -> list[dict[str, Any]]:
        """Every problem. Those only the owner can fix also say whether they still show up, and hold their latest failures."""
        evidence = self._evidence(conn)
        sessions = conn.execute("SELECT host, started_at, stats FROM sessions").fetchall()
        found = engine.find_problems(evidence, min_tasks)
        for p in found:
            if p["owner"]:
                p.update(engine.standing(p, sessions), latest=[e.to_dict() for e in evidence if e.signature == p["signature"] and not e.noise][:-4:-1])
        return found

    @traced
    def problems(self, recurring_only: bool = False) -> list[dict[str, Any]]:
        with self.connect() as conn:
            found = self._problems(conn, self._config_from(self.trust(conn))["min_tasks"])
        return [p for p in found if p["recurring"]] if recurring_only else found

    @traced
    def evaluate(self, first: str, second: str) -> dict[str, Any]:
        with self.connect() as conn:
            return compare_approaches(first, second, [row["stats"] for row in conn.execute("SELECT stats FROM sessions ORDER BY task_id")])

    @traced
    def past_failures(self, signature: str | None = None, limit: int = 20) -> list[dict[str, Any]]:
        with self.connect() as conn:
            rows = [e for e in self._evidence(conn) if not e.noise and (signature is None or e.signature == signature)]
        return [e.to_dict() for e in rows[::-1][: max(1, min(limit, 100))]]

    @traced
    def reusable(self) -> list[dict[str, Any]]:
        with self.connect() as conn:
            rows = conn.execute("SELECT reflection FROM sessions ORDER BY started_at, task_id").fetchall()
        return [found | {"session": row["reflection"]["session_id"]} for row in rows if row["reflection"] for found in row["reflection"]["reusable_knowledge"]]

    # Proposals

    def _cited(self, conn: psycopg.Connection[dict[str, Any]], ids: list[str]) -> list[Evidence]:
        rows = self._evidence(conn, list(ids))
        missing = set(ids) - {e.id for e in rows}
        if not ids or missing:
            raise ValueError(f"Evidence takes only ids of recorded failures (E-...), from review_past_failures. Not recorded: {', '.join(sorted(missing)) or 'none given'}. Notes belong in the reason, and a server's test result is attached by itself.")
        return rows

    def _check_content(self, conn: psycopg.Connection[dict[str, Any]], content: dict[str, Any]) -> None:
        """The rules every proposal must meet, checked when it is filed and again when it is approved."""
        if "experiment" in content:
            self.experiments.check_link(content, self.trust(conn))
        if content["kind"] == "improvement":
            if engine.owner_only(content["signature"]):
                raise ValueError(engine.FOR_OWNER)
            rows = self._cited(conn, content["evidence"])
            if len({e.task_id for e in rows}) < engine.MIN_TASKS or len({e.signature for e in rows}) != 1 or any(e.noise for e in rows):
                raise ValueError("An improvement needs the same failure, not a harmless one, in at least two separate sessions.")
        elif content["kind"] == "knowledge":
            self._cited(conn, content["evidence"])
        elif content["kind"] in ("prune", "consolidation"):
            known = {r["id"] for r in conn.execute("SELECT id FROM memories WHERE id = ANY(%s)", [content["memories"]])}
            if not content["memories"] or set(content["memories"]) - known:
                raise ValueError("Name memories that exist.")
        elif content["kind"] == "configuration":
            check_config(content["config"])
        elif content["kind"] == "benchmark":
            check_benchmark(content, self.trust(conn))
        elif content["kind"] == "history":
            self.methods.check_history(conn, content, self.trust(conn))
        elif content["kind"] == "method":
            check_method(content, self.trust(conn))
        elif content["kind"] == "skill":
            if content["evidence"]:
                self._cited(conn, content["evidence"])
            check_skill(content, self.trust(conn))
        elif content["kind"] in ("mcp-install", "mcp"):
            if content["evidence"]:
                self._cited(conn, content["evidence"])
            if content["kind"] == "mcp":
                check_registration(content, self.trust(conn), forbidden(self.home))
            else:
                check_install(content, forbidden(self.home))
        else:
            raise ValueError(f"Unknown kind of proposal: {content['kind']}")

    def _file(self, conn: psycopg.Connection[dict[str, Any]], content: dict[str, Any], actor: str) -> tuple[str, bool]:
        """File a proposal, or a newer version of one still waiting. A decided proposal is left alone."""
        self._check_content(conn, content)
        subject = content.get("subject") or content.get("signature") or content.get("statement") or content.get("config") or content.get("memories")
        pid = "P-" + digest([content["kind"], content["author"], subject])[:8]
        content_hash = digest({"id": pid, **content})
        with self._proposal_lock(conn):
            last = conn.execute("SELECT version, content_hash FROM proposals WHERE id = %s ORDER BY version DESC LIMIT 1", [pid]).fetchone()
        if last and (last["content_hash"] == content_hash or pid in self.trust(conn)):
            return pid, False
        version = last["version"] + 1 if last else 1
        conn.execute("INSERT INTO proposals (id, version, content, content_hash) VALUES (%s, %s, %s, %s)", [pid, version, Jsonb(content), content_hash])
        if content["kind"] in ("knowledge", "consolidation"):
            self._remember(
                conn, [{"key": f"proposal:{pid}", "category": "knowledge", "origin": "rules", "host": "any", "title": content["title"], "body": content["statement"], "signatures": [], "evidence": content["evidence"], "confidence": 1.0}]
            )
        self._audit(conn, actor, "proposal filed", {"proposal": pid, "version": version, "content_hash": content_hash})
        with self.repository.lock():
            self.repository.propose(pid, version, content, content_hash)
        return pid, True

    @traced
    def propose(self, signature: str) -> str:
        """File the rules' own proposal for a recurring problem."""
        problem = next((p for p in self.problems() if p["signature"] == signature), None)
        if problem is None:
            raise ValueError(f"No failure with the signature {signature} was recorded.")
        with self.connect() as conn:
            return self._file(conn, engine.draft(problem), "agent")[0]

    @traced
    def propose_custom(self, title: str, solution: str, benefit: str, evidence: list[str]) -> str:
        """File an improvement in the agent's own words. It must cite one shared failure from two or more sessions."""
        with self.connect() as conn:
            rows = self._cited(conn, evidence)
            tasks = sorted({e.task_id for e in rows})
            signature = rows[0].signature
            content = engine.advice(signature)
            return self._file(
                conn,
                {
                    "kind": "improvement",
                    "signature": signature,
                    "title": _line(title, 120, "The title"),
                    "class": engine.classify(signature, rows[0].family, len(tasks), False),
                    "problem": f"Seen in {len(tasks)} separate sessions, {len(rows)} times in total.",
                    "hypothesis": content["cause"],
                    "solution": _line(solution, 600, "The solution"),
                    "benefit": _line(benefit, 300, "The benefit"),
                    "lesson": content["lesson"],
                    "type": content["type"],
                    "origin": tasks[0],
                    "tasks": tasks,
                    "evidence": sorted({e.id for e in rows}),
                    "frequency": len(tasks),
                    "reusability": content["reuse"],
                    "complexity": content["complexity"],
                    "risk": content["risk"],
                    "confidence": engine.confidence(signature, len(tasks)),
                    "dependencies": [],
                    "approval_level": 3,
                    "author": "agent",
                },
                "agent",
            )[0]

    def _propose_change(self, content: dict[str, Any], author: str) -> str:
        with self.connect() as conn:
            return self._file(conn, {"author": author, "evidence": [], "approval_level": 2, **content}, author)[0]

    @traced
    def propose_knowledge(self, title: str, statement: str, evidence: list[str], replaces: str | None = None, author: str = "agent") -> str:
        if replaces and replaces not in {k["id"] for k in self.knowledge()}:
            raise ValueError(f"{replaces} is not approved knowledge.")
        return self._propose_change({"kind": "knowledge", "title": _line(title, 120, "The title"), "statement": _line(statement, 1000, "The statement"), "evidence": sorted(set(evidence)), "replaces": replaces}, author)

    @traced
    def propose_consolidation(self, memories: list[str], title: str, statement: str, author: str = "agent") -> str:
        if len(set(memories)) < 2:
            raise ValueError("Name at least two memories to merge.")
        return self._propose_change({"kind": "consolidation", "title": _line(title, 120, "The title"), "statement": _line(statement, 1000, "The statement"), "memories": sorted(set(memories))}, author)

    @traced
    def propose_prune(self, memories: list[str], reason: str, author: str = "agent") -> str:
        return self._propose_change({"kind": "prune", "title": f"Stop using {len(set(memories))} memories", "reason": _line(reason, 300, "The reason"), "memories": sorted(set(memories))}, author)

    def proposals(self, status: str | None = None) -> list[dict[str, Any]]:
        with self.connect() as conn:
            trust = self.trust(conn)
            floor = self._config_from(trust)["min_tasks"]
            rows = conn.execute("SELECT DISTINCT ON (id) * FROM proposals ORDER BY id, version DESC").fetchall()
        result = []
        for row in rows:
            decided = trust.get(row["id"])
            content = decided["content"] if decided else row["content"]
            if content["kind"] == "improvement" and (engine.owner_only(content["signature"]) or (not decided and content["frequency"] < floor)):
                continue  # Ideas only the owner can carry out were filed until 0.1.4. Their signed decisions stay on record.
            item = {
                "id": row["id"],
                "version": decided["version"] if decided else row["version"],
                "status": decided["status"] if decided else "proposed",
                "content_hash": decided["content_hash"] if decided else row["content_hash"],
                **content,
            }
            item["priority"] = engine.priority(content) if content["kind"] == "improvement" else None
            if decided:
                item["decided"] = {"at": decided["at"], "reason": decided["reason"]}
            if status in (None, item["status"]):
                result.append(item)
        return sorted(result, key=lambda p: (p["status"] != "proposed", -(p["priority"] or 0), p["id"]))

    def todo(self) -> list[dict[str, Any]]:
        """Approved ideas, server tests and skill tests that still wait for someone to act. `filed` names what was proposed since for the same failures."""
        known = self.proposals()
        tested = {p.get("install") for p in known if p["kind"] == "mcp"}
        compared = {x["benchmark"]["proposal"] for x in self.experiments.list(1000) if x.get("benchmark")}
        benchmarks = {b["proposal"] for b in self.experiments.benchmarks()} - compared
        found = []
        for p in known:
            waits = {"improvement": True, "mcp-install": p["id"] not in tested, "benchmark": p["id"] in benchmarks}
            if p["status"] != "approved" or not waits.get(p["kind"]):
                continue
            fixes = [q for q in known if q["kind"] in ("skill", "knowledge", "mcp-install", "mcp") and q["status"] in ("proposed", "approved") and set(q["evidence"]) & set(p["evidence"])]
            found.append(p | {"filed": fixes if p["kind"] == "improvement" else []})
        return found

    def proposal(self, proposal_id: str) -> dict[str, Any]:
        item = next((p for p in self.proposals() if p["id"] == proposal_id), None)
        if item is None:
            raise ValueError(f"No proposal {proposal_id}.")
        with self.connect() as conn:
            item["proof"] = [e.to_dict() | {"source": self._source_check(e)} for e in self._evidence(conn, item["evidence"])[::-1][:25]]
            item["remembered"] = conn.execute("SELECT id, title, body FROM memories WHERE id = ANY(%s) ORDER BY id", [item.get("memories", [])]).fetchall()
            trust = self.trust(conn)
        if item["kind"] == "skill":
            current = active_versions(trust).get(item["skill"])
            item["trials"] = self.skills.trials(item["content_hash"])
            item["difference"] = difference(current["text"], item["text"]) if current and item["status"] == "proposed" else ""
        if item["kind"] == "benchmark":
            item["in_use"] = next((b["tests"] for b in self.experiments.benchmarks() if b["skill"] == item["skill"] and b["proposal"] != item["id"]), [])
        if item["kind"] == "method":
            item["tries"] = self.methods.tries(item)
            current = active_methods(trust).get(item["slot"])
            item["difference"] = difference(current["code"], item["code"]) if current and item["status"] == "proposed" else ""
        if "experiment" in item:
            item["tried"] = self.experiments.read(item["experiment"])
        if item["kind"] == "mcp" and item["action"] != "remove":
            running = active_servers(trust).get(item["server"])
            item["difference"] = difference(server_text(running), server_text(item)) if running and item["status"] == "proposed" else ""
        return item

    def _source_check(self, item: Evidence) -> str:
        """Read the original session file again and compare. The stored copy is not taken on trust."""
        file = Path(item.path)
        if not Path(item.path.partition("#")[0]).exists():  # `file.db#id` names one session inside a database file.
            return "the session file is gone"
        session = adapter(item.task_id.split(":")[0]).parse(file)
        # pi-lens-ignore: python-cross-language-method -- a function of AEF
        again = {e.id: e for e in engine.collect(session)} if session else {}
        found = again.get(item.id)
        return "matches the session file" if found and (found.excerpt, found.command) == (item.excerpt, item.command) else "does not match the session file"

    def versions(self, proposal_id: str) -> list[dict[str, Any]]:
        with self.connect() as conn:
            rows = conn.execute("SELECT version, content, created_at FROM proposals WHERE id = %s ORDER BY version", [proposal_id]).fetchall()
        if not rows:
            raise ValueError(f"No proposal {proposal_id}.")
        result, before = [], {}
        for row in rows:
            changed = {k: {"from": before.get(k), "to": v} for k, v in row["content"].items() if before.get(k) != v}
            result.append({"version": row["version"], "created_at": row["created_at"].isoformat(timespec="seconds"), "changed": changed})
            before = row["content"]
        return result

    def knowledge(self) -> list[dict[str, Any]]:
        with self.connect() as conn:
            return [{"id": pid, "title": c["title"], "statement": c["statement"]} for pid, c in self._knowledge_from(self.trust(conn)).items()]

    # Only the owner

    @traced
    def decide(self, proposal_id: str, action: str, unlock: Unlock, seen_hash: str, reason: str = "") -> dict[str, Any]:
        """Sign one decision over the exact text the owner saw. Approving an improvement allows work on it and installs nothing."""
        private, db_password = self.key.unlock(unlock)
        reason = redact(reason.strip())[:500]
        # The database lock always comes before the file lock, here and in _file, so the two can never wait for each other.
        with self.connect(self.database.dsn("owner", db_password)) as conn, self._proposal_lock(conn), self.repository.lock():
            trust = self.trust(conn)
            row = conn.execute("SELECT * FROM proposals WHERE id = %s ORDER BY version DESC LIMIT 1", [proposal_id]).fetchone()
            if row is None:
                raise ValueError(f"No proposal {proposal_id}.")
            current = trust.get(proposal_id)
            content_hash = current["content_hash"] if current else row["content_hash"]
            content = current["content"] if current else row["content"]
            if seen_hash != content_hash or digest({"id": proposal_id, **content}) != content_hash:
                raise ValueError("This proposal changed after you opened it. Read it again before you decide.")
            next_status(current["status"] if current else "proposed", action)
            if action == "approve":
                self._check_content(conn, content)
            chain = self._chain(conn)
            stored = {r["seq"] for r in conn.execute("SELECT seq FROM decisions")}
            record = make_record(len(chain) + 1, proposal_id, action, content_hash, reason, datetime.now(UTC).isoformat(), chain[-1]["hash"] if chain else GENESIS)
            item = {"record": record, "hash": digest(record)}
            item["signature"] = sign(private, item["hash"])
            for old in [*chain, item]:
                if old["record"]["seq"] not in stored:
                    conn.execute("INSERT INTO decisions VALUES (%s, %s, %s, %s)", [old["record"]["seq"], Jsonb(old["record"]), old["hash"], old["signature"]])
            self._audit(conn, "owner", action, {"proposal": proposal_id, "decision": item["hash"]})
            for old in chain[len(self.repository.decisions()) :]:
                (self.repository.root / "decisions" / f"{old['record']['seq']:05d}.json").write_text(pretty(old))
            after = self.trust_after(trust, item, content, row["version"])
            self.repository.decide(item, content, self._config_from(after), skill_files(after))
        done = {"id": proposal_id, "status": after[proposal_id]["status"], "decision": item["hash"]}
        # The decision stands even when a host cannot be told. A server that is no longer approved does not start, whatever a host lists.
        return done | ({"hosts": self.servers.sync()} if content["kind"] in ("mcp", "mcp-install") else {})

    @staticmethod
    def trust_after(trust: dict[str, dict[str, Any]], item: dict[str, Any], content: dict[str, Any], version: int) -> dict[str, dict[str, Any]]:
        record = item["record"]
        status = next_status(trust[record["proposal"]]["status"] if record["proposal"] in trust else "proposed", record["action"])
        return trust | {record["proposal"]: {"status": status, "content": content, "at": record["at"], "content_hash": record["content_hash"], "reason": record["reason"], "version": version}}

    @traced
    def set_config(self, changes: dict[str, Any], passphrase: str) -> dict[str, Any]:
        config = check_config({**self.config(), **changes})
        self.key.unlock(passphrase)
        # The number makes going back to older values a new proposal, not a repeat of a decided one.
        number = sum(p["kind"] == "configuration" for p in self.proposals()) + 1
        pid = self._propose_change({"kind": "configuration", "title": f"Change the settings (change {number})", "config": config, "signature": f"configuration:{number}", "approval_level": 3}, "owner")
        self.decide(pid, "approve", passphrase, self.proposal(pid)["content_hash"], "Set by the owner")
        return config

    # Checking everything

    @traced
    def verify(self) -> list[str]:
        """Every sign that the record was altered. An empty list means it adds up."""
        found: list[str] = []
        with self.connect() as conn:
            prev = GENESIS
            for number, row in enumerate(conn.execute("SELECT * FROM audit ORDER BY seq").fetchall(), 1):
                if row["seq"] != number or row["record"]["prev"] != prev or digest(row["record"]) != row["hash"]:
                    found.append(f"Audit entry {number} was changed or removed.")
                    break
                prev = row["hash"]
                if row["record"]["action"] == "key created" and self.key.exists and row["record"]["detail"] != self.key.info():
                    found.append("The owner key is not the one that was first made.")
            try:
                trust = self.trust(conn)
                chain = self._chain(conn)
            except IntegrityError as error:
                return [*found, str(error)]
            if len(chain) != len(self.repository.decisions()):
                found.append("The git record is missing signed decisions.")
            if len(chain) != len(conn.execute("SELECT seq FROM decisions").fetchall()):
                found.append("The database is missing signed decisions.")
            with self.repository.lock():
                found += self.repository.check({pid: t["content"] for pid, t in trust.items()}, {i["hash"] for i in chain}, self._config_from(trust), skill_files(trust))
        return found

    def overview(self) -> dict[str, Any]:
        """Everything the page shows first."""
        broken = self.verify()
        with self.connect() as conn:
            sessions = conn.execute("SELECT task_id, host, started_at, reflection->>'failures' AS failures, reflection->>'tool_calls' AS calls FROM sessions ORDER BY started_at, task_id").fetchall()
            evidence, problems = self._evidence(conn), self._problems(conn)
            audit = [r["record"] for r in conn.execute("SELECT record FROM audit ORDER BY seq DESC LIMIT 12")]
            counts = {r["category"]: r["n"] for r in conn.execute("SELECT category, count(DISTINCT key) AS n FROM memories GROUP BY category")}
        try:
            proposals, knowledge, config, problems = self.proposals(), self.knowledge(), self.config(), self.problems()
            servers = self.servers.list()
            report = self.experiments.report(limit=8)
            skills = [s | {"performance": self.skills.performance(s["name"])} for s in self.skills.list() if s["status"] == "approved"]
        except IntegrityError:
            proposals, knowledge, config, problems = [], [], DEFAULT_CONFIG, problems
            skills, servers, report = [], [], None
        counts["knowledge"] = len(knowledge)
        return {
            "sessions": sessions,
            "failures": sum(not e.noise for e in evidence),
            "harmless": sum(e.noise for e in evidence),
            "problems": problems,
            "proposals": proposals,
            "knowledge": knowledge,
            "skills": skills,
            "servers": servers,
            "report": report,
            "memory": counts,
            "config": config,
            "integrity": broken,
            "audit": audit,
            "key": self.key.info() if self.key.exists else None,
            "passkeys": self.key.passkeys(),
        }
