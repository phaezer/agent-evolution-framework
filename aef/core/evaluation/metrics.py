"""What one session took, and what many took together. Counts only: a log does not say whether the work was right."""

from __future__ import annotations

from collections.abc import Iterable
from datetime import datetime
from statistics import median
from typing import Any

from aef.core.reflection.engine import collect, stats
from aef.schemas import Session

PAUSE = 300  # A longer gap between two messages is taken as someone being away, and is left out.
TOKENS = ("input", "output", "cached")


def active_seconds(stamps: Iterable[str]) -> int:
    """Time from message to message, without the long pauses."""
    times = []
    for stamp in stamps:
        try:
            times.append(datetime.fromisoformat(stamp).timestamp())
        except ValueError:
            continue
    times.sort()
    return round(sum(gap for a, b in zip(times, times[1:], strict=False) if (gap := b - a) <= PAUSE))


def measure(session: Session) -> dict[str, Any]:
    table = stats(session)
    found = collect(session)
    acted = [e for e in session.events if e.kind in ("tool", "model_error", "stopped")]
    failed_lines = {e.line for e in found if not e.noise}
    return {
        "calls": sum(row["calls"] for row in table.values()),
        "failed_calls": sum(row["failures"] for row in table.values()),
        "repeats": sum(a.is_error and (a.tool, a.args) == (b.tool, b.args) for a, b in zip(acted, acted[1:], strict=False)),
        "corrections": sum(e.family == "correction" for e in found),
        "requests": sum(e.kind == "user" and bool(e.text.strip()) for e in session.events),
        "clean_end": bool(acted) and acted[-1].kind != "stopped" and acted[-1].line not in failed_lines,
        "seconds": session.seconds,
        "tokens": {name: session.tokens.get(name, 0) for name in TOKENS},
        "cost": session.cost,
    }


def summarize(rows: Iterable[dict[str, Any]]) -> dict[str, Any]:
    """Rates and medians over sessions that used a tool. None where nothing was recorded, never a made-up zero."""
    rows = [row for row in rows if row and row["calls"]]
    calls = sum(row["calls"] for row in rows)

    def middle(values: Iterable[float]) -> float | None:
        known = [value for value in values if value]
        return round(median(known), 4) if known else None

    def share(part: int, whole: int) -> float | None:
        return round(part / whole, 3) if whole else None

    return {
        "sessions": len(rows),
        "clean_end_rate": share(sum(row["clean_end"] for row in rows), len(rows)),
        "call_success_rate": share(calls - sum(row["failed_calls"] for row in rows), calls),
        "repeats_per_session": share(sum(row["repeats"] for row in rows), len(rows)),
        "corrections_per_session": share(sum(row["corrections"] for row in rows), len(rows)),
        "median_seconds": middle(row["seconds"] for row in rows),
        "median_tokens": middle(row["tokens"]["input"] + row["tokens"]["output"] for row in rows),
        "median_cost": middle(row["cost"] for row in rows),
    }
