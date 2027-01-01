"""What a skill may look like, and which version counts. Skill text is untrusted until the owner signs it."""

from __future__ import annotations

import difflib
import re
import unicodedata
from pathlib import PurePosixPath
from typing import Any

import yaml

from aef.core.redact import redact

NAME = re.compile(r"[a-z0-9]+(-[a-z0-9]+)*")
MAX_TEXT = 20_000
MAX_TESTS = 5
ACTIONS = ("create", "modify", "rollback", "deprecate")


def parse_skill(text: str) -> dict[str, str]:
    """Return name, description and body, or raise ValueError with the rule that was broken."""
    if len(text) > MAX_TEXT:
        raise ValueError(f"A skill may have at most {MAX_TEXT} characters.")
    hidden = sorted({f"U+{ord(c):04X}" for c in text if unicodedata.category(c) in ("Cc", "Cf", "Co", "Cs") and c not in "\n\t"})
    if hidden:
        raise ValueError(f"The skill has characters a reader cannot see: {', '.join(hidden[:5])}.")
    if redact(text) != text:
        raise ValueError("The skill seems to contain a secret. Remove it.")
    match = re.fullmatch(r"---\n(.*?)\n---\n(.*)", text, re.DOTALL)
    if not match:
        raise ValueError("A skill starts with YAML frontmatter between two --- lines.")
    try:
        fields = yaml.safe_load(match[1])
    except yaml.YAMLError:
        raise ValueError("The frontmatter is not valid YAML.") from None
    # Other fields can widen what a skill may do, such as allowed-tools, so none are accepted.
    if not isinstance(fields, dict) or set(fields) != {"name", "description"}:
        raise ValueError("The frontmatter needs exactly two fields: name and description.")
    name, description, body = fields["name"], fields["description"], match[2].strip()
    if not isinstance(name, str) or len(name) > 64 or not NAME.fullmatch(name):
        raise ValueError("The name uses lowercase letters, numbers and single hyphens, 64 characters at most.")
    if not isinstance(description, str) or not 20 <= len(description.strip()) <= 1024:
        raise ValueError("The description must have 20 to 1024 characters and say when to use the skill.")
    if not body:
        raise ValueError("The skill has no instructions.")
    return {"name": name, "description": description.strip(), "body": body}


def check_tests(tests: list[dict[str, Any]]) -> list[dict[str, Any]]:
    """A test is a prompt, the files it starts with, and a shell command that exits 0 when the work is right."""
    if not 1 <= len(tests) <= MAX_TESTS:
        raise ValueError(f"A skill needs 1 to {MAX_TESTS} tests.")
    for test in tests:
        if set(test) != {"name", "prompt", "files", "check"}:
            raise ValueError("A test has exactly these fields: name, prompt, files, check.")
        if not all(isinstance(test[key], str) and 0 < len(test[key].strip()) <= 4000 for key in ("name", "prompt", "check")):
            raise ValueError("The name, prompt and check of a test must have 1 to 4000 characters.")
        if not isinstance(test["files"], dict) or len(test["files"]) > 20:
            raise ValueError("The files of a test are at most 20 paths with their text.")
        for path, content in test["files"].items():
            pure = PurePosixPath(path)
            if not path or pure.is_absolute() or ".." in pure.parts or not isinstance(content, str) or len(content) > MAX_TEXT:
                raise ValueError(f"The test file {path!r} must be a relative path with text of at most {MAX_TEXT} characters.")
    if len({test["name"] for test in tests}) != len(tests):
        raise ValueError("Two tests have the same name.")
    return tests


def active_versions(trust: dict[str, dict[str, Any]]) -> dict[str, dict[str, Any]]:
    """The newest approved version of each skill, as {name: {proposal, **content}}. Deprecated skills are left out.

    Revoking the newest version brings the one before it back, because this is computed again on every read.
    """
    newest: dict[str, dict[str, Any]] = {}
    for pid, item in trust.items():
        content = item["content"]
        if item["status"] != "approved" or content["kind"] != "skill":
            continue
        if content["skill"] not in newest or content["skill_version"] > newest[content["skill"]]["skill_version"]:
            newest[content["skill"]] = {"proposal": pid, "approved_at": item["at"], **content}
    return {name: content for name, content in sorted(newest.items()) if content["action"] != "deprecate"}


def difference(before: str, after: str) -> str:
    return "\n".join(difflib.unified_diff(before.splitlines(), after.splitlines(), "before", "after", lineterm=""))


def verdict(runs: list[dict[str, Any]]) -> dict[str, Any]:
    """Compare passes with the new text against passes with what is there today. Runs that could not finish do not count."""
    valid = [run for run in runs if run["outcome"] in ("pass", "fail")]
    score = {arm: {"passed": sum(r["outcome"] == "pass" for r in valid if r["arm"] == arm), "runs": sum(r["arm"] == arm for r in valid)} for arm in ("before", "after")}
    before, after = score["before"], score["after"]
    if len(valid) != len(runs) or not before["runs"] or before["runs"] != after["runs"]:
        result = "unfinished"
    elif after["passed"] > before["passed"]:
        result = "better"
    else:
        result = "worse" if after["passed"] < before["passed"] else "no difference"
    return {"result": result, **score, "not_counted": len(runs) - len(valid)}
