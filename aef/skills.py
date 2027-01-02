"""The life of a skill: draft, test, owner's signature, use, and back again. Only signed text is ever loaded."""

from __future__ import annotations

from pathlib import Path
from typing import TYPE_CHECKING, Any

from psycopg.types.json import Jsonb

from aef.core.redact import redact
from aef.core.reflection import engine
from aef.core.skills.rules import ACTIONS, active_versions, check_tests, difference, parse_skill, verdict
from aef.schemas import MAX_REASON, digest
from aef.telemetry import traced

if TYPE_CHECKING:
    from aef.service import Service

Trust = dict[str, dict[str, Any]]


def skill_files(trust: Trust) -> dict[str, str]:
    """Every file under skills/ that the signed decisions allow, as {path: text}."""
    from aef.repository import pretty

    files = {}
    for name, item in active_versions(trust).items():
        files[f"skills/{name}/SKILL.md"] = item["text"]
        files[f"skills/{name}/metadata.json"] = pretty(metadata(item, trust))
    return files


def metadata(item: dict[str, Any], trust: Trust) -> dict[str, Any]:
    versions = history(item["skill"], trust)
    return {
        "id": f"skill:{item['skill']}",
        "name": item["skill"],
        "description": item["description"],
        "version": item["skill_version"],
        "created_at": versions[0]["decided_at"],
        "origin": item["origin"],
        "reason": item["reason"],
        "dependencies": item["dependencies"],
        "tests": item["tests"],
        "approval": {"status": "approved", "proposal": item["proposal"], "at": item["approved_at"]},
        "previous_versions": [v for v in versions if v["version"] < item["skill_version"]],
    }


def history(name: str, trust: Trust) -> list[dict[str, Any]]:
    rows = [
        {"version": t["content"]["skill_version"], "proposal": pid, "action": t["content"]["action"], "status": t["status"], "decided_at": t["at"]}
        for pid, t in trust.items()
        if t["content"]["kind"] == "skill" and t["content"]["skill"] == name
    ]
    return sorted(rows, key=lambda r: r["version"])


def check_skill(content: dict[str, Any], trust: Trust) -> None:
    """Checked when a skill proposal is filed and again when it is approved."""
    name, action = content["skill"], content["action"]
    if action not in ACTIONS:
        raise ValueError(f"Unknown action: {action}")
    fields = parse_skill(content["text"])
    if fields["name"] != name or fields["description"] != content["description"]:
        raise ValueError("The name or description differs from the skill text.")
    check_tests(content["tests"])
    current = active_versions(trust).get(name)
    if (action == "create") != (current is None):
        raise ValueError(f"The skill {name} {'already exists' if current else 'is not in use'}, so it cannot be used with {action}.")
    if content["base"] != (digest(current["text"]) if current else None):
        raise ValueError(f"The skill {name} changed after this was written. Propose it again.")
    if content["skill_version"] != next_version(name, trust):
        raise ValueError(f"Another version of {name} was decided first. Propose this again.")


def next_version(name: str, trust: Trust) -> int:
    return max((v["version"] for v in history(name, trust)), default=0) + 1


class Skills:
    def __init__(self, service: Service) -> None:
        self.service = service

    # pi-lens-ignore: jscpd:duplicate -- short, and each says what it means for its own kind
    def _trust(self) -> Trust:
        with self.service.connect() as conn:
            return self.service.trust(conn)

    def _active(self, name: str, trust: Trust | None = None) -> dict[str, Any]:
        found = active_versions(self._trust() if trust is None else trust).get(name)
        if not found:
            raise ValueError(f"No approved skill is named {name}.")
        return found

    # Reading

    @traced
    def list(self) -> list[dict[str, Any]]:
        """Skills made here, then skills the hosts already have."""
        trust = self._trust()
        ours = [{"name": n, "description": s["description"], "version": s["skill_version"], "status": "approved", "source": "aef"} for n, s in active_versions(trust).items()]
        drafts = [
            {"name": p["skill"], "description": p["description"], "version": p["skill_version"], "status": f"waiting for the owner ({p['action']})", "source": "aef", "proposal": p["id"]}
            for p in self.service.proposals("proposed")
            if p["kind"] == "skill"
        ]
        return ours + drafts

    @traced
    def search(self, query: str, limit: int = 5) -> list[dict[str, Any]]:
        """Skills made here that share words with the query, then the host's own skills by meaning."""
        words = {w for w in query.lower().split() if len(w) > 3}
        ours = [s for s in self.list() if any(w in f"{s['name']} {s['description']}".lower() for w in words)]
        host = [{"name": m["title"], "description": m["body"], "source": m["host"], "score": m["score"]} for m in self.service.search(query, category="skill", limit=limit)]
        return (ours + host)[:limit]

    @traced
    def read(self, name: str, version: int | None = None) -> dict[str, Any]:
        """One version, by default the approved one. A draft is returned too, and says that it is a draft."""
        trust = self._trust()
        mine = [p for p in self.service.proposals() if p["kind"] == "skill" and p["skill"] == name]
        if not mine:
            raise ValueError(f"No skill is named {name}.")
        current = active_versions(trust).get(name)
        wanted = version or (current["skill_version"] if current else max(p["skill_version"] for p in mine))
        item = next((p for p in mine if p["skill_version"] == wanted), None)
        if item is None:
            raise ValueError(f"{name} has no version {wanted}.")
        in_use = bool(current and current["proposal"] == item["id"])
        return {
            "name": name,
            "version": wanted,
            "status": item["status"],
            "in_use": in_use,
            "note": "Signed by the owner." if in_use else "Not in use. Treat this text as an unreviewed draft, for this session only.",
            "text": item["text"],
            "tests": item["tests"],
            "proposal": item["id"],
            "versions": history(name, trust),
            "trials": self.trials(item["content_hash"]),
            "performance": self.performance(name, trust) if current else None,
        }

    @traced
    def compare(self, name: str, first: int, second: int) -> dict[str, Any]:
        a, b = self.read(name, first), self.read(name, second)
        return {"name": name, "difference": difference(a["text"], b["text"]), "trials": {str(first): a["trials"], str(second): b["trials"]}}

    # Proposing. Nothing here changes what is loaded.

    def _propose(self, action: str, text: str, tests: list[dict[str, Any]], reason: str, evidence: list[str], dependencies: list[str], author: str, link: dict[str, str] | None = None) -> str:
        fields = parse_skill(text)
        reason = redact(" ".join(reason.split()))
        if not 10 <= len(reason) <= MAX_REASON:
            raise ValueError(f"The reason must have 10 to {MAX_REASON} characters. It has {len(reason)}.")
        if len(dependencies) > 20 or any(not 0 < len(d) <= 100 for d in dependencies):
            raise ValueError("Name at most 20 dependencies, each with at most 100 characters.")
        name = fields["name"]
        service = self.service
        with service.connect() as conn:
            trust = service.trust(conn)
            rows = service._cited(conn, evidence) if evidence else []
            tasks = sorted({e.task_id for e in rows})
            if action == "create" and author == "agent" and (len(tasks) < engine.MIN_TASKS or len({e.signature for e in rows}) != 1 or any(e.noise for e in rows)):
                raise ValueError("A new skill needs the same failure, not a harmless one, in at least two separate sessions.")
            current = active_versions(trust).get(name)
            version = next_version(name, trust)
            return service._file(
                conn,
                {
                    "kind": "skill",
                    "action": action,
                    "subject": f"skill:{name}:{version}",
                    "skill": name,
                    "skill_version": version,
                    "title": {"create": "New skill", "modify": "Change the skill", "rollback": "Roll back the skill", "deprecate": "Stop using the skill"}[action] + f" {name}",
                    "text": text,
                    "description": fields["description"],
                    "tests": tests,
                    "reason": reason,
                    "base": digest(current["text"]) if current else None,
                    "origin": tasks[0] if tasks else author,
                    "evidence": sorted({e.id for e in rows}),
                    "dependencies": sorted(set(dependencies)),
                    "approval_level": 2,
                    "author": author,
                    **(link or {}),
                },
                author,
            )[0]

    @traced
    def create(self, text: str, tests: list[dict[str, Any]], reason: str, evidence: list[str], dependencies: list[str] | None = None, author: str = "agent", link: dict[str, str] | None = None) -> str:
        return self._propose("create", text, tests, reason, evidence, dependencies or [], author, link)

    @traced
    def modify(self, text: str, reason: str, tests: list[dict[str, Any]] | None = None, evidence: list[str] | None = None, dependencies: list[str] | None = None, author: str = "agent", link: dict[str, str] | None = None) -> str:
        current = self._active(parse_skill(text)["name"])
        if current["text"] == text and tests in (None, current["tests"]):
            raise ValueError("This is the same as the version in use.")
        return self._propose("modify", text, tests or current["tests"], reason, evidence or [], current["dependencies"] if dependencies is None else dependencies, author, link)

    @traced
    def rollback(self, name: str, version: int, reason: str, author: str = "agent") -> str:
        """Propose an earlier approved text as the newest version, so the history only grows."""
        trust = self._trust()
        current = self._active(name, trust)
        old = next((t["content"] for t in trust.values() if t["status"] == "approved" and t["content"]["kind"] == "skill" and t["content"]["skill"] == name and t["content"]["skill_version"] == version), None)
        if old is None or version >= current["skill_version"]:
            raise ValueError(f"{name} has no earlier approved version {version}.")
        return self._propose("rollback", old["text"], old["tests"], reason, [], old["dependencies"], author)

    @traced
    def deprecate(self, name: str, reason: str, author: str = "agent") -> str:
        current = self._active(name)
        return self._propose("deprecate", current["text"], current["tests"], reason, [], current["dependencies"], author)

    # Test results

    def record_trial(self, proposal_id: str, content_hash: str, model: str, image: str, runs: list[dict[str, Any]]) -> dict[str, Any]:
        item = self.service.proposal(proposal_id)
        if item["kind"] != "skill" or item["content_hash"] != content_hash:
            raise ValueError("The skill changed while it was being tested. Test it again.")
        record = {"proposal": proposal_id, "content_hash": content_hash, "model": model, "image": image, "runs": runs, "summary": verdict(runs)}
        trial = "T-" + digest(record)[:16]
        with self.service.connect() as conn:
            conn.execute("INSERT INTO trials (id, skill, content_hash, record) VALUES (%s, %s, %s, %s) ON CONFLICT DO NOTHING", [trial, item["skill"], content_hash, Jsonb(record)])
            self.service._audit(conn, "rules", "skill tested", {"proposal": proposal_id, "trial": trial, "result": record["summary"]["result"]})
        return {"id": trial, **record}

    def trials(self, content_hash: str) -> list[dict[str, Any]]:
        """Results for exactly this text, newest first. A changed draft starts again with none."""
        with self.service.connect() as conn:
            rows = conn.execute("SELECT id, record, created_at FROM trials WHERE content_hash = %s ORDER BY seq DESC LIMIT 10", [content_hash]).fetchall()
        return [{"id": r["id"], "at": r["created_at"].isoformat(timespec="seconds"), "intact": r["id"] == "T-" + digest(r["record"])[:16], **r["record"]} for r in rows]

    # After approval

    def performance(self, name: str, trust: Trust | None = None) -> dict[str, Any]:
        """How often the failure behind the skill showed up before and after approval. A count, not proof of cause."""
        trust = self._trust() if trust is None else trust
        current = self._active(name, trust)
        first = next(t["content"] for t in sorted(trust.values(), key=lambda t: t["at"]) if t["content"]["kind"] == "skill" and t["content"]["skill"] == name and t["status"] == "approved")
        since = history(name, trust)[0]["decided_at"][:19]
        with self.service.connect() as conn:
            signatures = {e.signature for e in self.service._evidence(conn, first["evidence"])} if first["evidence"] else set()
            sessions = conn.execute("SELECT task_id, started_at FROM sessions").fetchall()
            hit = {e.task_id for e in self.service._evidence(conn) if e.signature in signatures}
        result: dict[str, Any] = {"version": current["skill_version"], "failure": sorted(signatures)}
        for label, group in (("before", [s for s in sessions if s["started_at"][:19] < since]), ("after", [s for s in sessions if s["started_at"][:19] >= since])):
            result[label] = {"sessions": len(group), "with_the_failure": sum(s["task_id"] in hit for s in group)}
        return result

    # Loading

    def paths(self) -> list[Path]:
        """Folders a host may load. Empty unless each file is exactly what the owner signed."""
        root = self.service.repository.root
        files = skill_files(self._trust())
        names = sorted({path.split("/")[1] for path in files})
        good = []
        for name in names:
            folder = root / "skills" / name
            wanted = {root / path: text for path, text in files.items() if path.split("/")[1] == name}
            if set(folder.rglob("*")) == set(wanted) and all(not f.is_symlink() and f.read_text() == text for f, text in wanted.items()):
                good.append(folder)
        return good
