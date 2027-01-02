"""Replay past sessions in order under other settings. What really failed in each session is the judge, not a model."""

from __future__ import annotations

from collections import defaultdict
from collections.abc import Callable
from typing import Any

import numpy as np

from aef.core.reflection.engine import MIN_TASKS, advice
from aef.schemas import Evidence

SKIPPED = ("model:", "network:model")  # Recall leaves these out too.


def replay(sessions: list[dict[str, Any]], evidence: list[Evidence], settings: dict[str, dict[str, Any]], embed: Callable[[list[str]], list[list[float]]]) -> dict[str, dict[str, Any]]:
    """`sessions` hold task_id, host, started_at and the vector of their first request. Each sees only what was known before it began."""
    sessions = sorted(sessions, key=lambda s: (s["started_at"], s["task_id"]))
    failures: dict[str, list[Evidence]] = defaultdict(list)
    for item in sorted(evidence, key=lambda e: (e.started_at, e.task_id, e.line, e.id)):
        if not item.noise:
            failures[item.task_id].append(item)
    tasks: dict[str, set[str]] = defaultdict(set)
    commands: dict[str, dict[str, None]] = defaultdict(dict)
    steps: list[dict[str, tuple[int, str]]] = []
    for session in sessions:
        known = {}
        for signature, seen in tasks.items():
            if len(seen) >= MIN_TASKS and not signature.startswith(SKIPPED):
                text = advice(signature)
                known[signature] = (len(seen), f"{text['title']}. {text['lesson']} {' '.join(commands[signature])[:400]}")
        steps.append(known)
        for item in failures[session["task_id"]]:
            tasks[item.signature].add(item.task_id)
            if item.command:
                commands[item.signature][item.command[:120]] = None
    texts = sorted({text for known in steps for _, text in known.values()})
    vectors = dict(zip(texts, embed(texts), strict=True)) if texts else {}
    matrix = np.array([s["vector"] for s in sessions]) if sessions else np.zeros((0, 1))
    signatures = [sorted({e.signature for e in failures[s["task_id"]]}) for s in sessions]
    arms = {label: {"sessions": len(sessions), "notes": 0, "useful": 0, "possible": 0, "sessions_with_notes": 0} for label in settings}
    for index, (session, known) in enumerate(zip(sessions, steps, strict=True)):
        happened = {advice(s)["lesson"] for s in signatures[index] if s in known}
        scores = matrix[:index] @ matrix[index]
        # pi-lens-ignore: unchecked-numeric-parse-python -- numpy numbers
        found = [(float(scores[i]), f"session:{s['task_id']}", signatures[i]) for i, s in enumerate(sessions[:index]) if s["host"] == session["host"] and signatures[i]]
        # pi-lens-ignore: unchecked-numeric-parse-python -- numpy numbers
        found += [(float(np.dot(vectors[text], matrix[index])), f"problem:{signature}", [signature]) for signature, (_, text) in known.items()]
        found.sort(key=lambda row: (-row[0], row[1]))
        for label, config in settings.items():
            arm = arms[label]
            recurring = {signature for signature, (count, _) in known.items() if count >= config["min_tasks"]}
            usable = [row for row in found if row[0] >= config["recall_min_score"] and (not row[1].startswith("problem:") or row[2][0] in recurring)][:25]
            notes = list(dict.fromkeys(advice(s)["lesson"] for _, _, own in usable for s in own if s in recurring))[: config["recall_limit"]]
            arm["notes"] += len(notes)
            arm["useful"] += len(happened.intersection(notes))
            arm["possible"] += len(happened)
            arm["sessions_with_notes"] += bool(notes)
    return arms
