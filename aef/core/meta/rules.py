"""Methods are replaceable ways of doing one narrow job. They may only choose among known failures, and never touch trust, wording or storage."""

from __future__ import annotations

import ast
from typing import Any

from aef.core.evaluation.rules import TODAY, judge_replay

SLOTS = {
    "recall": "Which known failures to warn about at the start of a task",
    "gaps": "Which recurring problems to put first",
}
MAX_CODE = 20_000
PICKS = 3  # How many problems count as "put first".
AHEAD = 10  # A problem put first was worth it when it came back within this many sessions.


def check_slot(slot: str) -> str:
    if slot not in SLOTS:
        raise ValueError(f"Choose one of: {', '.join(SLOTS)}.")
    return slot


def check_code(code: str) -> str:
    """Only the shape is checked here. Safety comes from the closed container, not from reading the code."""
    if not code.strip() or len(code) > MAX_CODE:
        raise ValueError(f"The code must have 1 to {MAX_CODE} characters.")
    try:
        tree = ast.parse(code)
    except (SyntaxError, ValueError) as error:
        raise ValueError(f"This is not valid Python: {error}") from None
    if not any(isinstance(node, ast.FunctionDef) and node.name == "choose" and len(node.args.args) == 1 for node in tree.body):
        raise ValueError("The code needs a function `choose(case)` that returns a list of signatures.")
    return code


def active_methods(trust: dict[str, dict[str, Any]]) -> dict[str, dict[str, Any]]:
    """The newest approved method of each slot. Revoking one brings the one before it back, and in the end the built-in way."""
    newest: dict[str, dict[str, Any]] = {}
    for pid, item in trust.items():
        content = item["content"]
        if item["status"] == "approved" and content["kind"] == "method" and content["method_version"] > newest.get(content["slot"], {"method_version": 0})["method_version"]:
            newest[content["slot"]] = {"proposal": pid, **content}
    return newest


def active_history(trust: dict[str, dict[str, Any]]) -> dict[str, Any] | None:
    """The newest approved history: the fixed set of sessions that all methods are judged on."""
    found = [{"proposal": pid, "content_hash": t["content_hash"], **t["content"]} for pid, t in trust.items() if t["status"] == "approved" and t["content"]["kind"] == "history"]
    return max(found, key=lambda h: h["history_version"]) if found else None


def next_method(slot: str, trust: dict[str, dict[str, Any]]) -> int:
    return max((t["content"]["method_version"] for t in trust.values() if t["content"]["kind"] == "method" and t["content"]["slot"] == slot), default=0) + 1


def next_history(trust: dict[str, dict[str, Any]]) -> int:
    return max((t["content"]["history_version"] for t in trust.values() if t["content"]["kind"] == "history"), default=0) + 1


def check_method(content: dict[str, Any], trust: dict[str, dict[str, Any]]) -> None:
    check_slot(content["slot"])
    check_code(content["code"])
    if "experiment" not in content:
        raise ValueError("A method needs the experiment that shows it is better.")
    if content["method_version"] != next_method(content["slot"], trust):
        raise ValueError("Another method for this was decided first. Run the experiment again.")


def score(cases: list[dict[str, Any]], answers: dict[str, list[list[str]]]) -> dict[str, dict[str, int]]:
    """Count notes that named something that then really happened. Answers were cleaned with `allowed` before."""
    arms = {}
    for label, given in answers.items():
        arm = {"sessions": len(cases), "notes": 0, "useful": 0, "possible": 0, "sessions_with_notes": 0}
        for case, answer in zip(cases, given, strict=True):
            arm["notes"] += len(answer)
            arm["useful"] += len(set(answer) & set(case["happened"]))
            arm["possible"] += min(case["limit"], len(case["happened"]))
            arm["sessions_with_notes"] += bool(answer)
        arms[label] = arm
    return arms


def allowed(answer: Any, case: dict[str, Any]) -> list[str]:
    """Keep only failures the case offered, once each, up to the limit. Anything else a method returns is dropped."""
    offered = {p["signature"] for p in case["problems"]}
    listed = answer if isinstance(answer, list) else []
    return list(dict.fromkeys(a for a in listed if isinstance(a, str) and a in offered))[: case["limit"]]


def judge_methods(cases: list[dict[str, Any]], answers: dict[str, list[list[str]]], failed: dict[str, str]) -> dict[str, Any]:
    """Better needs a better newer half without a loss in the older half, so a method fitted to old sessions does not win."""
    half = len(cases) // 2
    labels = [label for label in answers if label != TODAY]
    parts = {name: judge_replay(score(part, {k: v[a:b] for k, v in answers.items()}), labels)["arms"] for name, part, a, b in (("older", cases[:half], 0, half), ("newer", cases[half:], half, len(cases)))}
    arms = judge_replay(score(cases, answers), labels)["arms"]
    for label in labels:
        older, newer = parts["older"][label]["result"], parts["newer"][label]["result"]
        if label in failed:
            arms[label] |= {"result": "unfinished", "note": failed[label]}
        elif arms[label]["result"] == "better" and not (newer == "better" and older in ("better", "no difference")):
            arms[label]["result"] = "mixed"
    better = [label for label in labels if arms[label]["result"] == "better"]
    winner = min(better, key=lambda label: (-arms[label]["useful"], arms[label]["notes"], label)) if better else None
    return {"arms": arms, "halves": parts, "winner": winner}
