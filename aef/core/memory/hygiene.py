"""Find memories that repeat or contradict each other. Pure functions over vectors and text."""

from __future__ import annotations

import re
from itertools import combinations
from typing import Any

SAME = 0.92
RELATED = 0.6
_NEGATIVE = re.compile(r"(?i)\b(?:not|never|no|don't|do not|cannot|can't|isn't|doesn't|avoid|without|disabled?|stop)\b")
_OPPOSITES = [("always", "never"), ("enable", "disable"), ("allow", "forbid"), ("before", "after"), ("present", "missing"), ("works", "fails")]


def cosine(a: list[float], b: list[float]) -> float:
    dot = sum(x * y for x, y in zip(a, b, strict=True))
    size = (sum(x * x for x in a) * sum(y * y for y in b)) ** 0.5
    return dot / size if size else 0.0


def opposed(a: str, b: str) -> bool:
    low_a, low_b = a.lower(), b.lower()
    if bool(_NEGATIVE.search(a)) != bool(_NEGATIVE.search(b)):
        return True
    return any((x in low_a and y in low_b and x not in low_b) or (y in low_a and x in low_b and y not in low_b) for x, y in _OPPOSITES)


def compare(items: list[dict[str, Any]]) -> dict[str, list[dict[str, Any]]]:
    """Pairs that say the same thing, and related pairs that point opposite ways. A person decides which is right."""
    result: dict[str, list[dict[str, Any]]] = {"redundant": [], "contradictions": []}
    for a, b in combinations(items, 2):
        if a["category"] != b["category"]:
            continue
        score = cosine(a["embedding"], b["embedding"])
        if score < RELATED:
            continue
        pair = {"ids": sorted([a["id"], b["id"]]), "similarity": round(score, 2), "texts": [a["body"][:300], b["body"][:300]]}
        if opposed(a["body"], b["body"]):
            result["contradictions"].append(pair)
        elif score >= SAME:
            result["redundant"].append(pair)
    return result
