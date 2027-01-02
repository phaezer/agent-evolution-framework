"""Turn recorded sessions into questions whose answer is already known. Each question holds only what was known at that moment."""

from __future__ import annotations

from collections import defaultdict
from typing import Any

import numpy as np

from aef.core.evaluation.replay import SKIPPED
from aef.core.meta.rules import AHEAD, PICKS
from aef.core.reflection.engine import advice
from aef.schemas import Evidence


def problem(signature: str, seen: list[Evidence], similarity: float | None = None) -> dict[str, Any]:
    text = advice(signature)
    return {
        "signature": signature,
        "title": text["title"],
        "lesson": text["lesson"],
        "sessions": len({e.task_id for e in seen}),
        "times": len(seen),
        "recovered": sum(e.recovered for e in seen),
        "last_seen": max(e.started_at for e in seen),
        "commands": list(dict.fromkeys(e.command[:120] for e in seen if e.command))[-5:],
        "similarity": similarity,
    }


def _case(slot: str, now: dict[str, Any], past: list[tuple[dict[str, Any], list[str]]], seen: dict[str, list[Evidence]], config: dict[str, Any], vectors: dict[str, list[float]]) -> dict[str, Any] | None:
    recurring = {s: items for s, items in seen.items() if len({e.task_id for e in items}) >= config["min_tasks"]}
    if not recurring:
        return None
    recall = slot == "recall"

    def near(vector: list[float]) -> float:
        # pi-lens-ignore: unchecked-numeric-parse-python -- numpy numbers
        return round(float(np.dot(vector, now["vector"])), 4)

    problems = [problem(s, items, near(vectors[s]) if recall else None) for s, items in recurring.items()]
    return {
        "now": now["started_at"],
        "host": now["host"],
        "prompt": now["prompt"] if recall else "",
        "limit": config["recall_limit"] if recall else PICKS,
        "min_score": config["recall_min_score"],
        "problems": sorted(problems, key=lambda p: (-p["sessions"], -p["times"], p["signature"])),
        "past": [{"started_at": p["started_at"], "host": p["host"], "similarity": near(p["vector"]), "failures": failures} for p, failures in past if failures] if recall else [],
    }


def _sorted(sessions: list[dict[str, Any]], evidence: list[Evidence]) -> tuple[list[dict[str, Any]], dict[str, list[Evidence]]]:
    own: dict[str, list[Evidence]] = defaultdict(list)
    for item in sorted(evidence, key=lambda e: (e.started_at, e.task_id, e.line, e.id)):
        if not item.noise and not item.signature.startswith(SKIPPED):
            own[item.task_id].append(item)
    return sorted(sessions, key=lambda s: (s["started_at"], s["task_id"])), own


def _vectors(slot: str, own: dict[str, list[Evidence]], embed: Any) -> dict[str, list[float]]:
    names = sorted({e.signature for items in own.values() for e in items}) if slot == "recall" else []
    return dict(zip(names, embed([f"{advice(s)['title']}. {advice(s)['lesson']}" for s in names]), strict=True)) if names else {}


def make_case(slot: str, now: dict[str, Any], sessions: list[dict[str, Any]], evidence: list[Evidence], config: dict[str, Any], embed: Any) -> dict[str, Any] | None:
    """The question at this moment, made the same way as those a method is judged on. None when nothing recurs yet."""
    sessions, own = _sorted(sessions, evidence)
    seen: dict[str, list[Evidence]] = defaultdict(list)
    for items in own.values():
        for item in items:
            seen[item.signature].append(item)
    past = [(s, list(dict.fromkeys(e.signature for e in own[s["task_id"]]))) for s in sessions]
    return _case(slot, now, past, seen, config, _vectors(slot, own, embed))


def build_cases(slot: str, sessions: list[dict[str, Any]], evidence: list[Evidence], config: dict[str, Any], embed: Any) -> list[dict[str, Any]]:
    """`sessions` hold task_id, host, started_at, prompt and vector. `happened` is the answer and never leaves this process."""
    sessions, own = _sorted(sessions, evidence)
    vectors = _vectors(slot, own, embed)
    past = [(s, list(dict.fromkeys(e.signature for e in own[s["task_id"]]))) for s in sessions]
    seen: dict[str, list[Evidence]] = defaultdict(list)
    cases = []
    for index, session in enumerate(sessions):
        if case := _case(slot, session, past[:index], seen, config, vectors):
            known = {p["signature"] for p in case["problems"]}
            ahead = past[index : index + (1 if slot == "recall" else AHEAD)]
            cases.append(case | {"happened": sorted({s for _, failures in ahead for s in failures if s in known})})
        for item in own[session["task_id"]]:
            seen[item.signature].append(item)
    return cases


def question(case: dict[str, Any]) -> dict[str, Any]:
    """What a method gets to see: everything but the answer."""
    return {k: v for k, v in case.items() if k != "happened"}


def built_in(slot: str, case: dict[str, Any]) -> list[str]:
    """The way that ships with AEF, on the same question."""
    if slot == "gaps":
        return [p["signature"] for p in case["problems"]][: case["limit"]]
    offered = {p["signature"] for p in case["problems"]}
    found = [(p["similarity"], f"session:{i}", p["failures"]) for i, p in enumerate(case["past"]) if p["host"] == case["host"]]
    found += [(p["similarity"], f"problem:{p['signature']}", [p["signature"]]) for p in case["problems"]]
    found = sorted((row for row in found if row[0] >= case["min_score"]), key=lambda row: (-row[0], row[1]))[:25]
    return list(dict.fromkeys(s for _, _, failures in found for s in failures if s in offered))[: case["limit"]]
