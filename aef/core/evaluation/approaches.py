"""Compare two programs or tools by what was observed. Says so when there is too little to compare."""

from __future__ import annotations

from collections.abc import Iterable
from typing import Any

MIN_CALLS = 5


def compare_approaches(first: str, second: str, tables: Iterable[dict[str, Any]]) -> dict[str, Any]:
    rows: dict[str, dict[str, Any]] = {name: {"calls": 0, "failures": 0, "ms": 0, "sessions": 0} for name in (first, second)}
    for table in tables:
        for name, row in rows.items():
            if seen := table.get(name):
                row["sessions"] += 1
                for key in ("calls", "failures", "ms"):
                    row[key] += seen[key]
    for row in rows.values():
        row["failure_rate"] = round(row["failures"] / row["calls"], 3) if row["calls"] else None
        row["average_ms"] = round(row["ms"] / row["calls"]) if row["calls"] else None
    if min(row["calls"] for row in rows.values()) < MIN_CALLS:
        verdict = f"insufficient evidence: each needs at least {MIN_CALLS} recorded calls"
    else:
        a, b = rows[first]["failure_rate"], rows[second]["failure_rate"]
        verdict = "no observed difference in failures" if a == b else f"{first if a < b else second} failed less often"
    return {"observed": rows, "verdict": verdict, "limits": "Observed counts from different tasks, not a controlled test."}
