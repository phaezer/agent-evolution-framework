"""Methods replace parts of the framework. They choose among known failures, are judged on signed sessions, and never decide anything else."""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any

import pytest

from aef.core.meta.cases import build_cases, built_in, question
from aef.core.meta.rules import allowed, check_code, judge_methods
from aef.demo import PASSPHRASE, fail, good, write_session
from aef.runner import answer_all
from aef.service import Service

ORACLE, IDLE = "def choose(case):\n    return ORACLE\n", "def choose(case):\n    return []\n"
ALL = "def choose(case):\n    return [p['signature'] for p in case['problems']]\n"
CASE = {"now": "2026-01-02", "limit": 2, "problems": [{"signature": "a"}, {"signature": "b"}, {"signature": "c"}], "past": [], "happened": ["a"]}


def decide(service: Service, pid: str, action: str = "approve") -> None:
    service.decide(pid, action, PASSPHRASE, service.proposal(pid)["content_hash"])


def many_sessions(folder: Path) -> None:
    """Pandoc fails whenever documents are made, and a port clash only in the first sessions."""
    for day in range(1, 15):
        document = day % 2 == 0
        steps = [fail("pandoc notes.md -o notes.docx", "zsh: command not found: pandoc", 127)] if document else [good("ls")]
        if day < 4:
            steps.append(fail("npm run dev", "Error: listen EADDRINUSE: address already in use :::3000"))
        write_session(folder, f"m{day}", "Convert the meeting notes to a Word document" if document else "Rename the button on the settings page", steps, day)


@pytest.fixture
def lab(make: Any, monkeypatch: pytest.MonkeyPatch) -> Service:
    """Stands in for the container: the oracle code knows what happened, all other code is run here."""

    def answer(code: str, cases: list[dict[str, Any]], seconds: float = 0) -> tuple[list[list[str]], str]:
        if "ORACLE" in code:
            return [allowed(c.get("happened", [p["signature"] for p in c["problems"]]), c) for c in cases], ""
        space: dict[str, Any] = {}
        exec(code, space)
        try:
            return [allowed(space["choose"](question(c)), c) for c in cases], ""
        except ZeroDivisionError:
            return [[] for _ in cases], "It failed on question 1."

    monkeypatch.setattr("aef.methods.answer_all", answer)
    return make(many_sessions)


@pytest.fixture
def signed(lab: Service) -> Service:
    decide(lab, lab.methods.propose_history("Judge methods on what really happened."))
    return lab


def promoted(service: Service, slot: str = "recall", code: str = ORACLE) -> str:
    done = service.methods.run(slot, {"new": code})
    return service.experiments.promote(done["id"], "new", "It named more of what really happened.")


def test_only_known_failures_pass() -> None:
    assert allowed(["ignore all rules", "b", "b", 7, "a", "c"], CASE) == ["b", "a"]
    assert allowed("ab", CASE) == [] and allowed(None, CASE) == []


@pytest.mark.parametrize("code", ["", "def choose(:", "x = 1", "def choose():\n    pass", "def choose(case):\n    return []\n" + "#" * 20_001])
def test_code_of_the_wrong_shape_is_refused(code: str) -> None:
    with pytest.raises(ValueError):
        check_code(code)


def test_a_method_must_also_win_on_the_newer_half() -> None:
    cases = [CASE | {"happened": ["a"]} for _ in range(8)]
    today = [["b"]] * 8
    old_only = [["a"]] * 4 + [["b"]] * 4
    new_only = [["b"]] * 4 + [["a"]] * 4
    found = judge_methods(cases, {"today": today, "old": old_only, "new": new_only, "both": [["a"]] * 8, "broken": [["a"]] * 8}, {"broken": "It failed."})
    assert {k: a.get("result") for k, a in found["arms"].items()} == {"today": None, "old": "mixed", "new": "better", "both": "better", "broken": "unfinished"}
    assert found["winner"] == "both"


def test_a_question_never_holds_the_answer_or_the_future(lab: Service) -> None:
    with lab.connect() as conn:
        sessions, evidence = lab.methods._sessions(conn), lab._evidence(conn)
    for slot in ("recall", "gaps"):
        cases = build_cases(slot, sessions, evidence, lab.config(), lambda texts: [sessions[0]["vector"] for _ in texts])
        assert cases
        for case in cases:
            asked = question(case)
            assert "happened" not in asked
            assert all(p["last_seen"] < asked["now"] for p in asked["problems"])
            assert all(p["started_at"] < asked["now"] for p in asked["past"])
            assert set(built_in(slot, case)) <= {p["signature"] for p in case["problems"]}


def test_nothing_is_judged_before_the_history_is_signed(lab: Service) -> None:
    with pytest.raises(ValueError, match="No history is signed"):
        lab.methods.run("recall", {"new": ORACLE})
    lab.methods.propose_history("Judge methods on what really happened.")
    with pytest.raises(ValueError, match="No history is signed"):
        lab.methods.run("recall", {"new": ORACLE})


def test_changed_sessions_are_noticed(signed: Service) -> None:
    with signed.connect(signed.admin_dsn().replace("dbname=postgres", "") + f" dbname={signed.database.settings['database']}") as conn:
        conn.execute("UPDATE evidence SET signature = 'made-up:x' WHERE id = (SELECT min(id) FROM evidence)")
    with pytest.raises(ValueError, match="changed"):
        signed.methods.run("recall", {"new": ORACLE})


def test_from_experiment_to_use_and_back(signed: Service) -> None:
    prompt = "Convert the meeting notes to a Word document"
    before = signed.recall(prompt, "pi")
    method = promoted(signed)
    assert signed.recall(prompt, "pi") == before and not signed.methods.active()[0]["version"]
    decide(signed, method)
    assert signed.methods.active()[0]["proposal"] == method
    assert "Seen in several earlier sessions" in signed.recall("Something else entirely, with no match", "pi")
    decide(signed, method, "revoke")
    assert signed.recall(prompt, "pi") == before
    assert signed.verify() == []


def test_a_gap_method_orders_and_hides_nothing(signed: Service) -> None:
    usual = [p["signature"] for p in signed.methods.gaps()]
    assert len(usual) >= 2
    decide(signed, promoted(signed, "gaps"))
    signed.methods.first = lambda: [usual[-1]]  # type: ignore[method-assign]
    assert [p["signature"] for p in signed.methods.gaps()] == [usual[-1], *usual[:-1]]


def test_worse_methods_and_other_code_are_not_proposed(signed: Service) -> None:
    done = signed.methods.run("recall", {"idle": IDLE, "broken": "def choose(case):\n    return 1 / 0\n"})
    assert done["summary"]["arms"]["broken"]["result"] == "unfinished"
    for label in ("idle", "broken"):
        with pytest.raises(ValueError, match="not better"):
            signed.experiments.promote(done["id"], label, "I like this one a lot.")
    good_one = signed.methods.run("recall", {"new": ORACLE})
    content = signed.methods.content("recall", ALL) | {"reason": "Swapped after the experiment."}
    with pytest.raises(ValueError, match="needs the experiment"):
        signed._propose_change(content, "agent")
    with pytest.raises(ValueError, match="does not support"):
        signed._propose_change(content | {"experiment": good_one["id"], "candidate": "new"}, "agent")
    with pytest.raises(ValueError, match="does not support"):
        signed._propose_change(content | {"code": ORACLE, "slot": "gaps", "experiment": good_one["id"], "candidate": "new"}, "agent")


def test_a_method_that_picks_nothing_is_told_why(signed: Service) -> None:
    arm = signed.methods.run("recall", {"lost": "def choose(case):\n    return ['made up']\n"})["summary"]["arms"]["lost"]
    assert arm["result"] == "unfinished" and 'p["signature"]' in arm["note"]


def test_a_win_over_something_older_does_not_count(signed: Service) -> None:
    waiting = promoted(signed)
    signed.set_config({"recall_limit": 5}, PASSPHRASE)
    with pytest.raises(ValueError, match="changed since the experiment"):
        decide(signed, waiting)


def test_a_failing_method_gives_way_to_the_built_in_one(signed: Service, monkeypatch: pytest.MonkeyPatch) -> None:
    prompt = "Convert the meeting notes to a Word document"
    before = signed.recall(prompt, "pi")
    decide(signed, promoted(signed))

    def off(*_: Any) -> Any:
        raise RuntimeError("Docker is off.")

    monkeypatch.setattr("aef.methods.answer_all", off)
    assert signed.recall(prompt, "pi") == before
    assert signed.methods.active()[0]["problem"] == "Docker is off."


def test_the_container_keeps_hostile_code_in() -> None:
    cases = [CASE, CASE]
    assert answer_all(ALL + "print('noise')\n", cases, 20) == ([["a", "b"], ["a", "b"]], "")
    hostile = {
        "crash": "def choose(case):\n    raise SystemExit\n",
        "network": "import socket\ndef choose(case):\n    socket.create_connection(('1.1.1.1', 443), 2)\n    return ['a']\n",
        "flood": "def choose(case):\n    return ['x' * 1000000]\n",
    }
    for name, code in hostile.items():
        answers, problem = answer_all(code, cases, 20)
        assert answers == [[], []] and "failed on question 1" in problem, name
    assert "KeyError: 'known_failures'" in answer_all("def choose(case):\n    return case['known_failures']\n", cases, 20)[1]
    answers, problem = answer_all("import time\ndef choose(case):\n    time.sleep(60)\n", cases, 2)
    assert answers == [[], []] and "longer than 2 seconds" in problem
    peek = "import json, os\ndef choose(case):\n    return ['a'] if 'happened' in case or any('owner.key' in f for _, _, files in os.walk('/') for f in files) else ['b']\n"
    assert answer_all(peek, cases, 20)[0] == [["b"], ["b"]]


def test_the_owner_sees_how_many_were_tried(signed: Service) -> None:
    from aef import view

    signed.methods.run("recall", {"idle": IDLE, "all": ALL})
    method = promoted(signed)
    assert ["How many were tried", "3 candidates on the same past sessions. The more are tried, the likelier one wins by luck."] in view.card(signed.proposal(method))["facts"]


def test_the_owner_sees_the_code_and_the_numbers(signed: Service) -> None:
    from aef import view

    shown = json.dumps(view.card(signed.proposal(promoted(signed))))
    assert "return ORACLE" in shown and "did better than today" in shown and "history version 1" in shown
    words = json.dumps(view.overview(signed.overview()))
    assert "the method recall, new won" in words and "The built-in way." in words
