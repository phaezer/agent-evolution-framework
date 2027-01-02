"""The words the owner decides on: what a proposal is, and what is left to do after approving it."""

from __future__ import annotations

import os
import re
from pathlib import Path
from typing import Any

import pytest

from aef import cli, view
from aef.core.reflection import engine
from aef.demo import PASSPHRASE, fail, good, write_session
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


@pytest.mark.parametrize("name", [name for name, text in engine._ADVICE.items() if text["type"] not in engine.OWNER])
@pytest.mark.parametrize("author", ["rules", "agent"])
def test_an_approved_idea_says_who_makes_the_fix(name: str, author: str) -> None:
    after = view.following(idea(f"{name}:thing", author=author))
    assert after and after["head"] == "What to do now"
    said = " ".join(after["steps"])
    assert ("message below" in said) == bool(after["message"])
    assert after["message"]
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


def test_what_waits_for_an_agent(service: Service, capsys: pytest.CaptureFixture[str]) -> None:
    assert service.todo() == []
    for p in service.proposals("proposed"):
        service.decide(p["id"], "approve", PASSPHRASE, p["content_hash"])
    found = view.todo(service.todo())
    assert {item["id"] for item in found} == {p["id"] for p in service.proposals("approved")}
    pandoc = next(item for item in found if "pandoc" in item["title"])
    assert pandoc["label"] == "Idea" and pandoc["id"] in pandoc["message"] and not pandoc["filed"]

    evidence = [e["id"] for e in service.past_failures("missing-command:pandoc")]
    fact = service.propose_knowledge("Word files", "python-docx makes them here.", evidence)
    found = view.todo(service.todo())
    assert found[-1]["id"] == pandoc["id"] and fact in found[-1]["filed"][0]

    assert cli.run(cli.parser().parse_args(["todo", pandoc["id"]]), service) == 0
    shown = capsys.readouterr().out
    assert pandoc["message"] in shown and "Already filed" in shown
    with pytest.raises(ValueError, match="no message for an agent"):
        cli.run(cli.parser().parse_args(["todo", fact]), service)
    service.decide(pandoc["id"], "revoke", PASSPHRASE, service.proposal(pandoc["id"])["content_hash"])
    assert pandoc["id"] not in {p["id"] for p in service.todo()}


def test_every_owner_failure_has_a_suggestion_and_is_never_drafted() -> None:
    mine = {"model:login", "model:credit", "model:unavailable", "model:error", "network:model", "network:curl", "access:gh"}
    assert all(engine.owner_only(signature) for signature in mine)
    assert not any(engine.owner_only(s) for s in ("missing-command:x", "missing-path", "timeout:x", "host-limit:read", "other:x:y"))
    with pytest.raises(ValueError, match="Only the owner"):
        engine.draft({"recurring": True, "tasks": ["a", "b"], "owner": True, "signature": "access:gh"})


REFUSED = fail("gh pr create", "gh: authentication failed. Run gh auth login", 4)


def refused(later: int, step: Any) -> Any:
    """Two sessions in which gh is refused, then some that do something else."""

    def sessions(folder: Path) -> None:
        for n in (1, 2):
            write_session(folder, f"s{n}", "Open the pull request", [REFUSED], n)
        for n in range(later):
            write_session(folder, f"t{n}", "Look at the issues", [step], n + 3)

    return sessions


def test_what_only_the_owner_can_fix_is_listed_apart(make: Any, capsys: pytest.CaptureFixture[str]) -> None:
    service = make(sessions=refused(0, None))
    assert service.proposals() == [] and service.todo() == []
    with pytest.raises(ValueError, match="Only the owner"):
        service.propose("access:gh")
    with pytest.raises(ValueError, match="Only the owner"):
        service.propose_custom("Log in", "Log in to gh.", "It works.", [e["id"] for e in service.past_failures("access:gh")])
    seen = view.overview(service.overview())
    assert seen["rows"] == [] and seen["headline"][1] == "1 problem only you can fix."
    (mine,) = seen["yours"]
    assert mine["state"] == "Still happening" and "Check which login" in mine["suggestion"] and len(mine["log"]) == 2
    assert cli.run(cli.parser().parse_args(["problems"]), service) == 0
    shown = capsys.readouterr().out
    assert "RECURS" not in shown and "Yours to fix" in shown and mine["suggestion"] in shown


@pytest.mark.parametrize(("later", "step", "gone"), [(4, good("gh issue list"), False), (5, good("gh issue list"), True), (9, good("ls"), False)])
def test_it_is_gone_only_after_sessions_that_could_have_shown_it(make: Any, later: int, step: Any, gone: bool) -> None:
    service = make(sessions=refused(later, step))
    (mine,) = view.overview(service.overview())["yours"]
    assert mine["quiet"] is gone and mine["state"] == ("No longer seen" if gone else "Still happening")


def test_it_comes_back_with_the_error(make: Any) -> None:
    service = make(sessions=refused(6, good("gh issue list")))
    assert view.yours(service.problems())[0]["quiet"]
    write_session(Path(os.environ["AEF_PI_SESSIONS"]), "again", "Open another one", [REFUSED], 20)
    service.ingest()
    assert not view.yours(service.problems())[0]["quiet"]


def test_standing_counts_the_agent_it_last_happened_in_and_days() -> None:
    problem = {"signature": "model:login", "last_host": "pi", "last_seen": "2026-03-01T09:00:00.000Z"}

    def session(host: str, day: str) -> dict[str, Any]:
        return {"host": host, "started_at": f"{day}T09:00:00+00:00", "stats": {}}

    assert engine.standing(problem, [session("claude-code", "2026-06-01")] * 9) == {"since": 0, "program": "", "quiet": False}
    assert not engine.standing(problem, [session("pi", "2026-03-30")])["quiet"]
    assert engine.standing(problem, [session("pi", "2026-03-31")])["quiet"]


def test_old_proposals_for_the_owner_leave_the_lists_but_not_the_record(make: Any, monkeypatch: pytest.MonkeyPatch) -> None:
    with monkeypatch.context() as before:  # As it was until 0.1.4.
        before.setattr(engine, "owner_only", lambda _: False)
        service = make(sessions=refused(0, None))
        (old,) = service.proposals()
        service.decide(old["id"], "approve", PASSPHRASE, old["content_hash"])
        assert [p["id"] for p in service.proposals("approved")] == [old["id"]]
    assert service.proposals() == [] and service.todo() == [] and service.verify() == []
    assert len(view.yours(service.problems())) == 1
