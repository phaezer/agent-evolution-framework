"""Fixed rules that judge an experiment. No model has a say, and the tests are ones the owner signed beforehand."""

from __future__ import annotations

from math import comb
from statistics import median
from typing import Any

from aef.core.skills.rules import NAME, check_tests

TODAY = "today"
MAX_CANDIDATES = 4
CLEAR = 0.05  # How likely a lead may be by luck alone and still be called clear.
MIN_AFTER = 5  # Sessions needed after an approval before its effect is judged.


def active_benchmarks(trust: dict[str, dict[str, Any]]) -> dict[str, dict[str, Any]]:
    """The newest approved benchmark of each skill. Revoking one brings the one before it back."""
    newest: dict[str, dict[str, Any]] = {}
    for pid, item in trust.items():
        content = item["content"]
        if item["status"] == "approved" and content["kind"] == "benchmark" and content["benchmark_version"] > newest.get(content["skill"], {"benchmark_version": 0})["benchmark_version"]:
            newest[content["skill"]] = {"proposal": pid, "content_hash": item["content_hash"], "approved_at": item["at"], **content}
    return dict(sorted(newest.items()))


def next_benchmark(skill: str, trust: dict[str, dict[str, Any]]) -> int:
    return max((t["content"]["benchmark_version"] for t in trust.values() if t["content"]["kind"] == "benchmark" and t["content"]["skill"] == skill), default=0) + 1


def check_benchmark(content: dict[str, Any], trust: dict[str, dict[str, Any]]) -> None:
    if len(content["skill"]) > 64 or not NAME.fullmatch(content["skill"]):
        raise ValueError("Name the skill with lowercase letters, numbers and single hyphens.")
    check_tests(content["tests"])
    if content["benchmark_version"] != next_benchmark(content["skill"], trust):
        raise ValueError(f"Another benchmark for {content['skill']} was decided first. Propose this again.")


def check_labels(labels: list[str]) -> None:
    if not 1 <= len(labels) <= MAX_CANDIDATES:
        raise ValueError(f"Compare 1 to {MAX_CANDIDATES} candidates.")
    for label in labels:
        if label == TODAY or len(label) > 40 or not NAME.fullmatch(label):
            raise ValueError(f"Name each candidate with lowercase letters, numbers and single hyphens, and not {TODAY!r}: {label!r}")


def luck(before: int, before_runs: int, after: int, after_runs: int) -> float:
    """Fisher's exact test, one side: how often chance alone gives a lead at least this large."""
    total, passed = before_runs + after_runs, before + after
    ways = sum(comb(after_runs, k) * comb(before_runs, passed - k) for k in range(after, min(after_runs, passed) + 1))
    return ways / comb(total, passed)


def judge_runs(runs: list[dict[str, Any]], labels: list[str]) -> dict[str, Any]:
    """Every candidate against today. A run that could not finish counts for nobody and leaves its arm unfinished."""
    arms: dict[str, dict[str, Any]] = {}
    for label in [TODAY, *labels]:
        own = [run for run in runs if run["arm"] == label]
        valid = [run for run in own if run["outcome"] in ("pass", "fail")]
        arms[label] = {
            "passed": sum(run["outcome"] == "pass" for run in valid),
            "runs": len(valid),
            "not_counted": len(own) - len(valid),
            **{name: round(median(run[name] for run in valid), 4) if valid else None for name in ("seconds", "tokens", "cost", "calls")},
        }
    today = arms[TODAY]
    for label in labels:
        arm = arms[label]
        if today["not_counted"] or arm["not_counted"] or not arm["runs"] or arm["runs"] != today["runs"]:
            arm["result"] = "unfinished"
        elif arm["passed"] == today["passed"]:
            arm["result"] = "no difference"
        else:
            ahead = arm["passed"] > today["passed"]
            first, second = (today, arm) if ahead else (arm, today)
            arm["result"] = "better" if ahead else "worse"
            # With more candidates, one is more likely to lead by luck, so each needs a stronger lead.
            arm["clear"] = luck(first["passed"], first["runs"], second["passed"], second["runs"]) <= CLEAR / len(labels)
    return {"arms": arms, "winner": _winner(arms, labels, lambda a: (-a["passed"], a["cost"] or 0, a["seconds"] or 0))}


def judge_replay(arms: dict[str, dict[str, Any]], labels: list[str]) -> dict[str, Any]:
    """Better means more useful notes without more wasted ones, or fewer wasted ones without losing a useful one."""
    today = arms[TODAY]
    for label in labels:
        arm = arms[label]
        more = (arm["useful"] > today["useful"]) - (arm["useful"] < today["useful"])
        wasted, wasted_today = arm["notes"] - arm["useful"], today["notes"] - today["useful"]
        cleaner = (wasted < wasted_today) - (wasted > wasted_today)
        arm["result"] = "no difference" if more == cleaner == 0 else "better" if min(more, cleaner) >= 0 else "worse" if max(more, cleaner) <= 0 else "mixed"
    return {"arms": arms, "winner": _winner(arms, labels, lambda a: (-a["useful"], a["notes"]))}


def _winner(arms: dict[str, dict[str, Any]], labels: list[str], rank: Any) -> str | None:
    better = [label for label in labels if arms[label]["result"] == "better"]
    return min(better, key=lambda label: (*rank(arms[label]), label)) if better else None


def judge_effect(before: dict[str, int], after: dict[str, int]) -> str:
    """Whether the failure behind a change shows up less since. Sessions differ, so this is a sign and not a proof."""
    if after["sessions"] < MIN_AFTER or not before["sessions"]:
        return "too early"
    a, b = before["with_the_failure"] / before["sessions"], after["with_the_failure"] / after["sessions"]
    if b > a:
        return "worse"
    if a == b:
        return "no change"
    clean = {name: side["sessions"] - side["with_the_failure"] for name, side in (("before", before), ("after", after))}
    return "better" if luck(clean["before"], before["sessions"], clean["after"], after["sessions"]) <= CLEAR else "better, could be luck"
