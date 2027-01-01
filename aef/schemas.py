"""Host-independent data shapes. Nothing here knows about Pi, Claude Code or the database."""

from __future__ import annotations

import hashlib
import json
from dataclasses import asdict, dataclass, field
from typing import Any

MAX_REASON = 1000


def canonical(value: Any) -> str:
    """One spelling per value, so equal content always has an equal hash."""
    return json.dumps(value, sort_keys=True, separators=(",", ":"), ensure_ascii=False)


def digest(value: Any) -> str:
    return hashlib.sha256(canonical(value).encode()).hexdigest()


@dataclass(frozen=True)
class Event:
    """One thing that happened in a session. kind: user | tool | model_error | stopped."""

    kind: str
    line: int
    text: str = ""
    call_id: str = ""
    tool: str = ""
    args: dict[str, Any] = field(default_factory=dict)
    is_error: bool = False
    ms: int = 0


@dataclass(frozen=True)
class Session:
    """A host session. One session is one task when recurrence is counted."""

    host: str
    session_id: str
    started_at: str
    cwd: str
    path: str
    events: tuple[Event, ...]
    cost: float = 0.0
    tokens: dict[str, int] = field(default_factory=dict)  # input, output, cached
    seconds: int = 0

    @property
    def task_id(self) -> str:
        return f"{self.host}:{self.session_id}"


@dataclass(frozen=True)
class Evidence:
    """A recorded failure, with the place in the source file that proves it."""

    id: str
    task_id: str
    started_at: str
    path: str
    line: int
    tool: str
    signature: str
    family: str
    noise: bool
    recovered: bool
    excerpt: str
    command: str

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)
