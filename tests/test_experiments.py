"""Experiments: judged by signed tests and fixed rules, kept for good, and never a way around the owner."""

from __future__ import annotations

import json
from collections.abc import Callable
from pathlib import Path
from typing import Any

import psycopg
import pytest

from aef.core.evaluation.metrics import active_seconds, measure, summarize
from aef.core.evaluation.rules import judge_effect, judge_replay, judge_runs, luck
from aef.demo import PASSPHRASE, fail, good, write_session
from aef.service import Service

TESTS = [{"name": "converts", "prompt": "Turn notes.md into a Word file", "files": {"notes.md": "# Notes"}, "check": "test -f notes.docx"}]
SETTINGS = {"more": {"recall_limit": 5}, "strict": {"recall_min_score": 1.0}}


def text(body: str) -> str:
    return f"---\nname: word-files\ndescription: Make Word files without pandoc. Use when asked for a docx file.\n---\n{body}\n"


GOOD, BAD = text("Use python-docx."), text("Use pandoc.")


def decide(service: Service, pid: str, action: str = "approve") -> None:
    service.decide(pid, action, PASSPHRASE, service.proposal(pid)["content_hash"])


def gap(service: Service) -> list[str]:
    return next(p for p in service.problems(recurring_only=True) if "pandoc" in p["signature"])["evidence"]


@pytest.fixture
def tried(monkeypatch: pytest.MonkeyPatch) -> list[str]:
    """Stands in for Docker and a model: only the text that names python-docx passes."""
    arms: list[str] = []

    def one(test: dict[str, Any], arm: str, skill: str | None, *_: Any) -> dict[str, Any]:
        arms.append(arm)
        return {"test": test["name"], "arm": arm, "outcome": "pass" if skill and "python-docx" in skill else "fail", "skill_read": True, "cost": 0.01, "seconds": 2.0, "tokens": 900, "calls": 3, "note": ""}

    monkeypatch.setattr("aef.experiments._one", one)
    return arms


@pytest.fixture
def signed(service: Service) -> Service:
    decide(service, service.experiments.propose_benchmark("word-files", TESTS, "Word files without pandoc"))
    return service


def experiment(service: Service, repeats: int = 5) -> dict[str, Any]:
    return service.experiments.run_skill("word-files", {"docx": GOOD, "pandoc": BAD}, "any/model", repeats)


# Rules


def run(arm: str, outcome: str) -> dict[str, Any]:
    return {"arm": arm, "outcome": outcome, "seconds": 1, "tokens": 1, "cost": 0.1, "calls": 1}


def test_luck_matches_known_values() -> None:
    assert luck(0, 2, 2, 2) == pytest.approx(1 / 6)
    assert luck(0, 5, 5, 5) == pytest.approx(1 / 252)
    assert luck(3, 3, 3, 3) == 1


def test_a_small_lead_is_called_better_but_not_clear() -> None:
    few = judge_runs([run("today", "fail")] * 2 + [run("a", "pass")] * 2, ["a"])
    assert (few["winner"], few["arms"]["a"]["result"], few["arms"]["a"]["clear"]) == ("a", "better", False)
    many = judge_runs([run("today", "fail")] * 5 + [run("a", "pass")] * 5, ["a"])
    assert many["arms"]["a"]["clear"] is True


def test_an_unfinished_run_never_makes_a_winner() -> None:
    done = judge_runs([run("today", "error"), run("today", "fail"), run("a", "pass"), run("a", "pass")], ["a"])
    assert done["winner"] is None and done["arms"]["a"]["result"] == "unfinished"


def test_settings_that_trade_useful_for_wasted_notes_do_not_win() -> None:
    arms = {"today": {"notes": 4, "useful": 2}, "loud": {"notes": 9, "useful": 3}, "clean": {"notes": 3, "useful": 2}, "mute": {"notes": 0, "useful": 0}}
    done = judge_replay(arms, ["loud", "clean", "mute"])
    assert {k: v.get("result") for k, v in done["arms"].items()} == {"today": None, "loud": "mixed", "clean": "better", "mute": "mixed"}
    assert done["winner"] == "clean"


def test_an_effect_needs_enough_sessions() -> None:
    assert judge_effect({"sessions": 10, "with_the_failure": 9}, {"sessions": 4, "with_the_failure": 0}) == "too early"
    assert judge_effect({"sessions": 10, "with_the_failure": 9}, {"sessions": 10, "with_the_failure": 0}) == "better"
    assert judge_effect({"sessions": 10, "with_the_failure": 2}, {"sessions": 10, "with_the_failure": 1}) == "better, could be luck"
    assert judge_effect({"sessions": 10, "with_the_failure": 1}, {"sessions": 10, "with_the_failure": 3}) == "worse"


# Metrics


def test_pauses_are_left_out_of_the_time() -> None:
    assert active_seconds(["2026-03-01T09:00:00.000Z", "2026-03-01T09:01:00Z", "2026-03-01T12:00:00Z", "", "2026-03-01T12:00:30Z"]) == 90


def test_claude_usage_is_counted_once_per_message(tmp_path: Path) -> None:
    from aef.adapters.claude_code import ClaudeCodeAdapter

    def line(ident: str, output: int) -> dict[str, Any]:
        return {"type": "assistant", "sessionId": "s", "timestamp": "2026-03-01T09:00:00Z", "message": {"id": ident, "content": [], "usage": {"input_tokens": 10, "output_tokens": output, "cache_read_input_tokens": 5}}}

    file = tmp_path / "s.jsonl"
    file.write_text("\n".join(json.dumps(x) for x in (line("m1", 1), line("m1", 7), line("m2", 3))))
    session = ClaudeCodeAdapter(tmp_path).parse(file)
    assert session and session.tokens == {"input": 20, "output": 10, "cached": 10}


def test_nothing_recorded_is_not_zero(service: Service) -> None:
    from aef.adapters.registry import adapter

    pi = adapter("pi")
    rows = [measure(s) for f in pi.discover() if (s := pi.parse(f))]
    seen = summarize(rows)
    assert seen["sessions"] == 12 and seen["median_tokens"] is None and seen["median_cost"]
    assert summarize([])["call_success_rate"] is None


# Skill experiments


def test_no_comparison_without_a_signed_benchmark(service: Service, tried: list[str]) -> None:
    waiting = service.experiments.propose_benchmark("word-files", TESTS, "Word files without pandoc")
    for _ in range(2):
        with pytest.raises(ValueError, match="no approved benchmark"):
            experiment(service)
        if service.proposal(waiting)["status"] == "proposed":
            decide(service, waiting)
            decide(service, waiting, "revoke")
    assert tried == []


def test_from_experiment_to_signed_skill(signed: Service, tried: list[str]) -> None:
    found = experiment(signed)
    assert tried[:3] == ["today", "docx", "pandoc"]
    assert found["summary"]["winner"] == "docx"
    assert signed.skills.paths() == []
    assert signed.experiments.read(found["id"])["intact"]
    made = signed.experiments.promote(found["id"], "docx", "It won on the benchmark", gap(signed))
    assert signed.skills.paths() == []
    assert signed.proposal(made)["tried"]["id"] == found["id"]
    decide(signed, made)
    assert (signed.skills.paths()[0] / "SKILL.md").read_text() == GOOD
    assert signed.verify() == []


def test_only_a_better_candidate_is_promoted(signed: Service, tried: list[str]) -> None:
    found = experiment(signed)
    with pytest.raises(ValueError, match="no difference"):
        signed.experiments.promote(found["id"], "pandoc", "I like this one more", gap(signed))


def test_a_result_is_void_when_the_skill_or_benchmark_changes(signed: Service, tried: list[str]) -> None:
    found = experiment(signed)
    made = signed.experiments.promote(found["id"], "docx", "It won on the benchmark", gap(signed))
    decide(signed, signed.experiments.propose_benchmark("word-files", [TESTS[0] | {"check": "test -s notes.docx"}], "An empty file must not pass"))
    with pytest.raises(ValueError, match="changed since the experiment"):
        decide(signed, made)
    assert signed.skills.paths() == []


def test_the_link_cannot_be_borrowed_for_another_text(signed: Service, tried: list[str]) -> None:
    found = experiment(signed)
    with pytest.raises(ValueError, match="does not support this exact text"):
        signed.skills.create(text("Something else."), TESTS, "It won on the benchmark", gap(signed), link={"experiment": found["id"], "candidate": "docx"})


def test_results_cannot_be_changed_and_a_forged_copy_shows(signed: Service, tried: list[str], admin: str) -> None:
    found = experiment(signed)
    with psycopg.connect(signed.database.agent()) as conn, pytest.raises(psycopg.errors.InsufficientPrivilege):
        conn.execute("UPDATE experiments SET record = '{}'")
    with psycopg.connect(admin, dbname=signed.database.settings["database"]) as conn:
        conn.execute("""UPDATE experiments SET record = jsonb_set(record, '{summary,arms,pandoc,result}', '"better"')""")
    assert signed.experiments.read(found["id"])["intact"] is False
    with pytest.raises(ValueError, match="altered"):
        signed.experiments.promote(found["id"], "pandoc", "It won on the benchmark", gap(signed))


@pytest.mark.parametrize("label", ["today", "../x", "Two Words", ""])
def test_bad_labels_are_refused(signed: Service, tried: list[str], label: str) -> None:
    with pytest.raises(ValueError, match="Name each candidate"):
        signed.experiments.run_skill("word-files", {label: GOOD}, "any/model", 1)
    assert tried == []


# What the owner sees and types


def test_page_and_terminal_say_what_was_tried(signed: Service, tried: list[str]) -> None:
    from aef import view

    found = experiment(signed)
    made = signed.experiments.promote(found["id"], "docx", "It won on the benchmark", gap(signed))
    card = view.card(signed.proposal(made))
    assert any("docx: passed 5 of 5 runs" in t for part in card["proof"] for _, t in part.get("texts", []))
    lines = view.trial(found | {"intact": True}).split("\n")
    assert lines[1].startswith("today: ")
    decide(signed, made)
    seen = {part["head"]: str(part["items"]) for part in view.overview(signed.overview())["results"]}
    assert "docx won" in seen["Latest experiments"] and "Too early" in seen["Did approved changes help?"]
    assert "word-files, version 1" in seen["Benchmarks you signed"]


def test_a_changed_benchmark_shows_both_versions(signed: Service) -> None:
    from aef import view

    made = signed.experiments.propose_benchmark("word-files", [TESTS[0] | {"check": "true"}], "Easier to pass this way")
    heads = [part["head"] for part in view.card(signed.proposal(made))["proof"] if "head" in part]
    assert heads == ["The tests you sign", "The tests in use today"]


def test_the_commands(signed: Service, tried: list[str], tmp_path: Path, capsys: pytest.CaptureFixture[str]) -> None:
    from aef import cli

    def aef(*words: str) -> str:
        assert cli.run(cli.parser().parse_args(words), signed) == 0
        return capsys.readouterr().out

    (tmp_path / "docx.md").write_text(GOOD)
    said = aef("experiment", "skill", "word-files", str(tmp_path / "docx.md"), "--model", "any/model")
    assert "docx: passed 3 of 3 runs" in said and "aef experiment promote X-" in said
    ident = signed.experiments.list()[0]["id"]
    assert "winner: docx" in aef("experiment", "list")
    made = aef("experiment", "promote", ident, "docx", "--reason", "It won on the benchmark", "--evidence", *gap(signed)).split()[0]
    decide(signed, made)
    assert "Too early" in aef("effect", made)
    assert "replayed, without a model" in aef("experiment", "settings", "strict:recall_min_score=1.0", "more:recall_limit=5,min_tasks=3")
    assert "Sessions by month" in aef("report") and json.loads(aef("report", "--json"))["months"]
    assert json.loads(aef("benchmark", "list"))[0]["skill"] == "word-files"
    with pytest.raises(ValueError, match="Write each candidate"):
        aef("experiment", "settings", "strict")


# Replaying settings


def test_settings_are_replayed_and_need_a_signature(service: Service) -> None:
    before = service.config()
    found = service.experiments.run_settings(SETTINGS)
    arms = found["summary"]["arms"]
    assert arms["strict"]["notes"] == 0 and arms["today"]["possible"] > 0
    assert found["summary"] == service.experiments.run_settings(SETTINGS)["summary"]
    assert service.config() == before and service.verify() == []


def test_replay_never_looks_ahead() -> None:
    from aef.core.evaluation.replay import replay
    from aef.schemas import Evidence

    def failure(task: str, day: int) -> Evidence:
        return Evidence(f"E-{task}", task, f"2026-03-0{day}", "f", 1, "bash", "missing-command:pandoc", "missing-capability", False, False, "", "pandoc")

    sessions = [{"task_id": t, "host": "pi", "started_at": f"2026-03-0{d}", "vector": [1.0]} for d, t in enumerate("abc", 1)]
    config = {"min_tasks": 2, "recall_min_score": 0.3, "recall_limit": 3}
    done = replay(sessions, [failure(t, d) for d, t in enumerate("abc", 1)], {"today": config}, lambda texts: [[1.0]] * len(texts))
    assert done["today"] == {"sessions": 3, "notes": 1, "useful": 1, "possible": 1, "sessions_with_notes": 1}


def test_bad_settings_and_too_few_sessions(service: Service, make: Callable[..., Service]) -> None:
    with pytest.raises(ValueError, match="min_tasks"):
        service.experiments.run_settings({"one": {"min_tasks": 1}})
    with pytest.raises(ValueError, match="in use"):
        service.experiments.run_settings({"same": {"min_tasks": 2}})
    with pytest.raises(ValueError, match="Too little"):
        make(lambda folder: None).experiments.run_settings(SETTINGS)


# After approval


def test_a_failure_that_comes_back_is_a_regression(signed: Service, tried: list[str], monkeypatch: pytest.MonkeyPatch) -> None:
    import os

    found = experiment(signed)
    made = signed.experiments.promote(found["id"], "docx", "It won on the benchmark", gap(signed))
    decide(signed, made)
    assert signed.experiments.effects(made)[0]["verdict"] == "too early"
    folder = Path(os.environ["AEF_PI_SESSIONS"])
    for day in range(1, 7):
        file = write_session(folder, f"n{day}", "Turn the letter into a Word file", [good("ls"), fail("pandoc a.md -o a.docx", "zsh: command not found: pandoc", 127)], day)
        file.write_text(file.read_text().replace("2026-03", "2099-03"))
    signed.ingest()
    effect = signed.experiments.effects(made)[0]
    assert effect["counts"]["after"] == {"sessions": 6, "with_the_failure": 6} and effect["verdict"] == "worse"
    report = signed.experiments.report()
    assert report["regressions"] == [made]
    assert report["months"][0]["month"] == "2099-03" and report["experiments"][0]["id"] == found["id"]


def test_ideas_have_no_effect_of_their_own(service: Service) -> None:
    idea = service.proposals("proposed")[0]["id"]
    with pytest.raises(ValueError, match="not decided"):
        service.experiments.effects(idea)
    decide(service, idea)
    with pytest.raises(ValueError, match="changed nothing"):
        service.experiments.effects(idea)
