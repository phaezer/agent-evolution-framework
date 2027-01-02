"""The words the owner decides on: what a proposal is, and what is left to do after approving it."""

from __future__ import annotations

import re
from pathlib import Path
from typing import Any

import pytest

from aef import view
from aef.core.reflection import engine
from aef.demo import PASSPHRASE
from aef.service import Service

ROOT = Path(__file__).parents[1]
TOOLS = set(re.findall(r"@server\.tool\(\)\n(?:\s+@.*\n)*\s+def (\w+)", (ROOT / "aef/mcp/self_evolution/server.py").read_text()))


def idea(signature: str, status: str = "approved", author: str = "rules") -> dict[str, Any]:
    text = engine.advice(signature)
    return {"id": "P-1", "kind": "improvement", "status": status, "author": author, "signature": signature, "title": text["title"], "type": text["type"]}


def test_every_kind_has_its_own_label() -> None:
    assert set(view.KINDS) == set(view.WORDS)
    labels = [k[0] for k in (*view.KINDS.values(), *view.ENDINGS.values())]
    assert len(set(labels)) == len(labels)


@pytest.mark.parametrize("name", engine._ADVICE)
@pytest.mark.parametrize("author", ["rules", "agent"])
def test_an_approved_idea_says_who_makes_the_fix(name: str, author: str) -> None:
    after = view.following(idea(f"{name}:thing", author=author))
    assert after and after["head"] == "What to do now"
    said = " ".join(after["steps"])
    assert ("message below" in said) == bool(after["message"])
    assert after["message"] or "yours to make" in said
    assert set(re.findall(r"\b[a-z]+(?:_[a-z]+)+\b", after["message"])) <= TOOLS


def test_the_message_comes_only_after_approval() -> None:
    before = view.following(idea("edit-mismatch", "proposed"))
    assert before and before["head"] == "If you approve" and not before["message"]
    assert "Nothing is installed or changed" in before["steps"][0] and "appears here after you approve" in before["steps"][1]
    assert view.following(idea("edit-mismatch", "rejected")) is None and view.following(idea("edit-mismatch", "revoked")) is None


def test_a_real_idea_from_waiting_to_approved(service: Service) -> None:
    first = next(p for p in service.proposals("proposed") if p["kind"] == "improvement")
    card = view.card(service.proposal(first["id"]))
    assert card["kind"]["label"] == "Idea" and not card["kind"]["live"]
    assert [a["label"] for a in card["actions"]] == ["Approve idea", "Reject idea"]
    service.decide(first["id"], "approve", PASSPHRASE, first["content_hash"])
    after = view.card(service.proposal(first["id"]))["next"]
    assert after and first["id"] in after["message"]


def test_the_page_has_the_logo_of_the_documentation() -> None:
    assert (ROOT / "aef/api/static/logo.svg").read_bytes() == (ROOT / "docs/assets/logo.svg").read_bytes()
