"""Who may change what. Trust is never a stored flag: it is recomputed from signed decisions every time it is read."""

from __future__ import annotations

from collections.abc import Callable, Iterable
from typing import Any

from aef.schemas import digest

GENESIS = "0" * 64
TRANSITIONS = {("proposed", "approve"): "approved", ("proposed", "reject"): "rejected", ("approved", "revoke"): "revoked"}
LEVELS = {
    0: "Automatic: reflect, analyse, retrieve, propose",
    1: "Sandbox only: drafts and tests",
    2: "Your approval: skills, knowledge, memory changes",
    3: "Your explicit approval: tools, permissions, network, configuration",
}


class IntegrityError(Exception):
    """The record does not add up. Nothing is trusted until a person looks."""


def next_status(status: str, action: str) -> str:
    try:
        return TRANSITIONS[status, action]
    except KeyError:
        raise ValueError(f"Cannot {action} a proposal that is {status}.") from None


def make_record(seq: int, proposal_id: str, action: str, content_hash: str, reason: str, at: str, prev: str) -> dict[str, Any]:
    return {"seq": seq, "proposal": proposal_id, "action": action, "content_hash": content_hash, "reason": reason, "at": at, "prev": prev}


def replay(decisions: Iterable[dict[str, Any]], check: Callable[[str, str], bool]) -> dict[str, dict[str, Any]]:
    """Walk the signed chain. Returns {proposal: {status, content_hash, at, reason}} or raises on the first thing that is wrong."""
    state: dict[str, dict[str, Any]] = {}
    prev = GENESIS
    for number, item in enumerate(decisions, 1):
        record = item["record"]
        if record["seq"] != number or record["prev"] != prev:
            raise IntegrityError(f"Decision {number} does not follow the one before it.")
        if digest(record) != item["hash"]:
            raise IntegrityError(f"Decision {number} was changed after it was made.")
        if not check(item["hash"], item["signature"]):
            raise IntegrityError(f"Decision {number} is not signed by the owner's key.")
        current = state.get(record["proposal"], {"status": "proposed", "content_hash": record["content_hash"]})
        if current["content_hash"] != record["content_hash"]:
            raise IntegrityError(f"Decision {number} is about different content than the decision before it.")
        try:
            status = next_status(current["status"], record["action"])
        except ValueError as error:
            raise IntegrityError(f"Decision {number}: {error}") from None
        state[record["proposal"]] = {"status": status, "content_hash": record["content_hash"], "at": record["at"], "reason": record["reason"]}
        prev = item["hash"]
    return state


def reconcile(a: list[dict[str, Any]], b: list[dict[str, Any]]) -> list[dict[str, Any]]:
    """The database and git each keep the chain. One may be behind, but they may never disagree."""
    short, long = sorted((a, b), key=len)
    if [x["hash"] for x in short] != [x["hash"] for x in long[: len(short)]]:
        raise IntegrityError("The database and the git record hold different decisions.")
    return long


def newest_approved(trust: dict[str, dict[str, Any]], kind: str, name: str) -> dict[str, dict[str, Any]]:
    """The newest approved version of each thing of one kind. `name` is the field that names it."""
    newest: dict[str, dict[str, Any]] = {}
    for pid, item in trust.items():
        content = item["content"]
        if item["status"] != "approved" or content["kind"] != kind:
            continue
        if content[name] not in newest or content[f"{name}_version"] > newest[content[name]][f"{name}_version"]:
            newest[content[name]] = {"proposal": pid, "approved_at": item["at"], **content}
    return newest
