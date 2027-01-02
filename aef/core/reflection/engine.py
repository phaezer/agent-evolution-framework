"""Reflection as pure functions: sessions in, findings out. No clock, no database, no model."""

from __future__ import annotations

import re
from collections import defaultdict
from collections.abc import Iterable
from datetime import datetime
from typing import Any

from aef.core.redact import redact
from aef.core.reflection.signatures import SHELL_TOOLS, program_of, read_failure
from aef.schemas import Event, Evidence, Session, digest

MIN_TASKS = 2  # Below two distinct tasks nothing is ever called recurring. Configuration may raise this, never lower it.

TEMPORARY = "temporary failure"
ISOLATED = "isolated knowledge gap"
PROCEDURAL = "recurring procedural problem"
CAPABILITY = "missing executable capability"
SYSTEMIC = "systemic limitation"
RECURRING = {PROCEDURAL, CAPABILITY, SYSTEMIC}
OWNER = ("environment", "permissions")  # Kinds of fix that no agent can make: a login, credit, the network, access.
QUIET_SESSIONS, QUIET_DAYS = 5, 30

_CORRECTION = re.compile(
    r"(?i)^\s*(?:no[,.!]? (?:that|this|not|don't|do not|you|i (?:said|meant|asked))\b|nope\b|that(?:'s| is) (?:wrong|not)|this is wrong|wrong[,.! ]|not what i|you (?:forgot|missed|ignored|broke)|"
    r"i (?:said|told you|asked for)|still (?:broken|failing|not working)|stop (?:doing|using)|undo that|revert that)"
)

# What each family means, in words the page shows. {name} is the program or tool.
_ADVICE: dict[str, dict[str, Any]] = {
    "missing-path": {
        "title": "Uses file paths that do not exist",
        "cause": "The agent acts on a path it assumed instead of one it listed.",
        "lesson": "List the folder before you read or use a path you have not seen.",
        "fix": "A short skill: confirm a path exists before using it.",
        "benefit": "Fewer failed reads and commands.",
        "type": "skill",
        "reuse": 5,
        "complexity": 1,
        "risk": 1,
    },
    "missing-command": {
        "title": "Reaches for a command that is not installed: {name}",
        "cause": "The program {name} is not on this machine's PATH.",
        "lesson": "{name} is not installed here. Use another way, or ask the owner to install it.",
        "fix": "Decide with the owner: install {name}, or record the local alternative.",
        "benefit": "The step stops failing in every task that needs {name}.",
        "type": "capability",
        "reuse": 4,
        "complexity": 2,
        "risk": 3,
    },
    "missing-tool": {
        "title": "Calls a tool that is not available: {name}",
        "cause": "The host does not offer a tool named {name}.",
        "lesson": "The tool {name} is not available in this host.",
        "fix": "Provide the tool {name}, or record which tool replaces it.",
        "benefit": "No wasted calls to a tool that is not there.",
        "type": "capability",
        "reuse": 4,
        "complexity": 3,
        "risk": 3,
    },
    "edit-mismatch": {
        "title": "Edits with text that no longer matches the file",
        "cause": "The edit was written from memory or from an old read.",
        "lesson": "Read the exact lines again right before you edit them.",
        "fix": "A short skill: re-read before editing.",
        "benefit": "Edits land the first time.",
        "type": "skill",
        "reuse": 5,
        "complexity": 1,
        "risk": 1,
    },
    "model-login": {
        "title": "Sessions start while the model is logged out",
        "cause": "The host was started without a valid login, often by a background job.",
        "lesson": "This host has been logged out in many sessions. Tell the owner to log in.",
        "fix": "Log in to this agent again. If you did not start these sessions yourself, find the background job that does and turn it off.",
        "benefit": "Sessions stop dying before they do any work.",
        "type": "environment",
        "reuse": 4,
        "complexity": 1,
        "risk": 2,
    },
    "model-unavailable": {
        "title": "Sessions ask for a model this account cannot use",
        "cause": "The host is set to a model name that is gone or not allowed here.",
        "lesson": "This host has asked for a model it cannot use before. Tell the owner which one.",
        "fix": "Set a model your account can use in the settings of this agent, or of the job that starts these sessions.",
        "benefit": "Sessions stop failing on their first message.",
        "type": "environment",
        "reuse": 3,
        "complexity": 1,
        "risk": 2,
    },
    "model-credit": {
        "title": "The model account has no credit or quota left",
        "cause": "The account behind the model had no credit left, or its plan does not allow the call.",
        "lesson": "Model credit has run out here before. Tell the owner when a call is refused for credit.",
        "fix": "Add credit, change your plan, or pick another model.",
        "benefit": "Work is not cut off partway.",
        "type": "environment",
        "reuse": 3,
        "complexity": 1,
        "risk": 2,
    },
    "model": {
        "title": "The model stops with an error",
        "cause": "The service behind the model failed, or the reason was not recorded.",
        "lesson": "Model calls have failed here before. Save progress before long steps.",
        "fix": "Look at the status page of the service behind your model. If it keeps failing, pick another model.",
        "benefit": "Fewer sessions cut short.",
        "type": "environment",
        "reuse": 3,
        "complexity": 1,
        "risk": 2,
    },
    "usage": {
        "title": "Commands are rejected over {name}",
        "cause": "The program on this machine reads {name} differently from what the agent expects. An alias can cause this.",
        "lesson": "Commands here have been rejected over {name}. Check for an alias, and call the program by its full path.",
        "fix": "A reference note on how {name} behaves on this machine.",
        "benefit": "Fewer rejected commands.",
        "type": "knowledge",
        "reuse": 3,
        "complexity": 1,
        "risk": 1,
    },
    "timeout": {
        "title": "{name} keeps running out of time",
        "cause": "The work takes longer than the limit it is given.",
        "lesson": "Give {name} a longer limit, or run it in the background.",
        "fix": "A workflow note for long-running {name} work.",
        "benefit": "Less time lost to killed commands.",
        "type": "knowledge",
        "reuse": 3,
        "complexity": 2,
        "risk": 1,
    },
    "network": {
        "title": "No network connection for {name}",
        "cause": "The service behind {name} could not be reached.",
        "lesson": "Check the connection before you retry {name}.",
        "fix": "Check your connection, proxy or VPN, and whether the service {name} talks to is up.",
        "benefit": "Fewer sessions cut short.",
        "type": "environment",
        "reuse": 2,
        "complexity": 3,
        "risk": 2,
    },
    "access": {
        "title": "{name} is refused access",
        "cause": "The credentials or permissions {name} runs with do not allow this.",
        "lesson": "{name} lacks access here. Ask the owner, do not work around it.",
        "fix": "Check which login or permissions {name} uses. Give it access only if your agent should have it.",
        "benefit": "Blocked work is raised early.",
        "type": "permissions",
        "reuse": 2,
        "complexity": 2,
        "risk": 5,
    },
    "host-limit": {
        "title": "Runs into a limit the host sets on {name}",
        "cause": "A host rule blocks this use of {name}.",
        "lesson": "Read large files in parts, and stay inside the folder the host allows.",
        "fix": "A short note on the host's limits for {name}.",
        "benefit": "Fewer refused calls.",
        "type": "knowledge",
        "reuse": 3,
        "complexity": 1,
        "risk": 1,
    },
    "blind-retry": {
        "title": "Repeats the same failing {name} call",
        "cause": "The call was repeated with no change after it failed.",
        "lesson": "After a failure, change something before you run {name} again.",
        "fix": "A short skill: read the error, then change the call.",
        "benefit": "Less time and cost spent on repeats.",
        "type": "skill",
        "reuse": 4,
        "complexity": 1,
        "risk": 1,
    },
    "correction": {
        "title": "The owner gave the same correction again",
        "cause": "An earlier correction was not carried into later sessions.",
        "lesson": "The owner has corrected this before. Look up the correction first.",
        "fix": "Record the correction as knowledge, in the owner's words.",
        "benefit": "The owner says it once.",
        "type": "knowledge",
        "reuse": 4,
        "complexity": 1,
        "risk": 1,
    },
    "other": {
        "title": "{name} fails with a message the rules do not know",
        "cause": "Not known. The rules did not recognise the message.",
        "lesson": "{name} has failed this way before. Read the recorded evidence first.",
        "fix": "Read the evidence and decide what would prevent it.",
        "benefit": "Depends on the cause.",
        "type": "investigation",
        "reuse": 2,
        "complexity": 3,
        "risk": 2,
    },
}


def advice(signature: str) -> dict[str, Any]:
    """Fixed wording for a signature. Raw log text never gets in, because this text can reach a prompt."""
    kind, _, rest = signature.partition(":")
    name = re.sub(r"[^\w.+-]", "", rest.split(":")[0])[:40] or "the tool"
    name = "the model" if signature == "network:model" else name
    source = _ADVICE.get(signature.replace(":", "-")) or _ADVICE.get(kind, _ADVICE["other"])
    return {key: value.format(name=name) if isinstance(value, str) else value for key, value in source.items()}


def owner_only(signature: str) -> bool:
    """Whether only the owner can fix this. Such a failure is recorded with a suggestion and never proposed."""
    return advice(signature)["type"] in OWNER


def standing(problem: dict[str, Any], sessions: Iterable[dict[str, Any]]) -> dict[str, Any]:
    """Whether a problem still shows up. Only later sessions of the agent it last happened in count, and for a program only those that used it."""
    host, last = problem["last_host"], problem["last_seen"][:19]
    kind, _, rest = problem["signature"].partition(":")
    program = "" if kind == "model" or rest == "model" else rest
    later = [s for s in sessions if s["host"] == host and s["started_at"][:19] > last]
    since = sum(not program or program in s["stats"] for s in later)
    days = max(((datetime.fromisoformat(s["started_at"][:19]) - datetime.fromisoformat(last)).days for s in later), default=0)
    return {"since": since, "program": program, "quiet": since >= QUIET_SESSIONS or days >= QUIET_DAYS}


def _command(event: Event) -> str:
    args = event.args
    value = args.get("command") or args.get("code") or args.get("path") or args.get("file_path")
    return redact(str(value if value is not None else args))[:400]


def _excerpt(text: str) -> str:
    text = redact(text.strip())
    return text if len(text) <= 700 else f"{text[:200]}\n[...]\n{text[-480:]}"


def _program(event: Event) -> str:
    return (program_of(event.args) if event.tool.lower() in SHELL_TOOLS else "") or event.tool.lower()


def collect(session: Session) -> list[Evidence]:
    """Every failure in a session, each with the line that proves it."""
    found: list[Evidence] = []
    tools = [event for event in session.events if event.kind in ("tool", "model_error")]

    def add(event: Event, signature: str, family: str, noise: bool, recovered: bool, suffix: str = "") -> None:
        # The id comes from the host's own call id. A forked or resumed session copies old calls, and the copy gets the same id.
        ident = "E-" + digest([session.host, event.call_id or f"{session.session_id}:{event.line}", suffix])[:12]
        found.append(Evidence(ident, session.task_id, session.started_at, session.path, event.line, event.tool or "owner", signature, family, noise, recovered, _excerpt(event.text), _command(event) if event.tool else ""))

    run = 1
    for index, event in enumerate(tools):
        previous = tools[index - 1] if index else None
        repeat = previous is not None and previous.is_error and event.is_error and event.kind == "tool" and (previous.tool, previous.args) == (event.tool, event.args)
        run = run + 1 if repeat else 1
        if not event.is_error:
            continue
        reading = read_failure(event)
        later = tools[index + 1 :]
        recovered = any(not other.is_error and _program(other) == _program(event) for other in later[:5])
        add(event, reading.signature, reading.family, reading.noise, recovered)
        if run == 3:
            add(event, f"blind-retry:{_program(event)}", "procedure", False, recovered, "retry")
    for index, event in enumerate(e for e in session.events if e.kind == "user"):
        if index and _CORRECTION.search(event.text) and len(event.text) < 2000:
            words = " ".join(re.findall(r"[a-z0-9']+", redact(event.text).lower())[:12])
            add(event, f"correction:{digest(words)[:10]}", "correction", False, False)
    return found


def stats(session: Session) -> dict[str, Any]:
    """Calls and failures per program, used to compare approaches. Harmless nonzero exits do not count as failures."""
    table: dict[str, dict[str, int]] = defaultdict(lambda: {"calls": 0, "failures": 0, "ms": 0})
    for event in session.events:
        if event.kind != "tool":
            continue
        row = table[_program(event)]
        row["calls"] += 1
        row["ms"] += event.ms
        row["failures"] += bool(event.is_error and not read_failure(event).noise)
    return {key: table[key] for key in sorted(table)}


def classify(signature: str, family: str, tasks: int, recovered: bool, min_tasks: int = MIN_TASKS) -> str:
    """The five classes of problem. One task alone can only be temporary or isolated."""
    if tasks < max(MIN_TASKS, min_tasks):
        return TEMPORARY if recovered or family == "environment" else ISOLATED
    if family == "missing-capability":
        return CAPABILITY
    if family == "environment":
        return SYSTEMIC
    return PROCEDURAL


def confidence(signature: str, tasks: int) -> float:
    """Grows with distinct tasks: 2 give 0.67, 3 give 0.75, 9 give 0.9. Unrecognised messages are worth 30% less."""
    return round(tasks / (tasks + 1) * (0.7 if signature.startswith("other:") else 1.0), 2)


def find_problems(evidence: Iterable[Evidence], min_tasks: int = MIN_TASKS) -> list[dict[str, Any]]:
    """Group failures by signature across tasks. Noise is left out. The order never depends on the input order."""
    unique = {item.id: item for item in sorted(evidence, key=lambda e: (e.started_at, e.task_id, e.line), reverse=True)}
    groups: dict[str, list[Evidence]] = defaultdict(list)
    for item in unique.values():
        if not item.noise:
            groups[item.signature].append(item)
    problems = []
    for signature, items in groups.items():
        items.sort(key=lambda e: (e.started_at, e.task_id, e.line, e.id))
        tasks = sorted({e.task_id for e in items})
        label = classify(signature, items[0].family, len(tasks), all(e.recovered for e in items), min_tasks)
        text = advice(signature)
        problems.append(
            {
                "signature": signature,
                "title": text["title"],
                "class": label,
                "recurring": label in RECURRING,
                "owner": owner_only(signature),
                "tasks": tasks,
                "last_seen": items[-1].started_at,
                "last_host": items[-1].task_id.split(":")[0],
                "occurrences": len(items),
                "recovered": sum(e.recovered for e in items),
                "evidence": [e.id for e in items],
                "confidence": confidence(signature, len(tasks)),
                "hypothesis": text["cause"],
                "lesson": text["lesson"],
                "suggestion": text["fix"],
            }
        )
    return sorted(problems, key=lambda p: (-len(p["tasks"]), -p["occurrences"], p["signature"]))


def reusable(session: Session) -> list[dict[str, Any]]:
    """Recoveries: a call failed, and a changed call to the same program then worked."""
    tools = [event for event in session.events if event.kind == "tool"]
    ids = {(e.line, e.signature): e for e in collect(session)}
    found = []
    for index, event in enumerate(tools):
        if not event.is_error:
            continue
        reading = read_failure(event)
        proof = ids.get((event.line, reading.signature))
        if reading.noise or proof is None:
            continue
        for other in tools[index + 1 : index + 6]:
            if not other.is_error and _program(other) == _program(event) and other.args != event.args:
                found.append(
                    {
                        "signature": reading.signature,
                        "failed": _command(event),
                        "worked": _command(other),
                        "evidence": [proof.id],
                        "worked_at_line": other.line,
                        "note": "The second call worked after the first failed. That it fixed the cause is a hypothesis.",
                    }
                )
                break
    return found


def reflect(session: Session, history: Iterable[Evidence] = (), min_tasks: int = MIN_TASKS) -> dict[str, Any]:
    """The full record for one session, judged against what is already known."""
    own = collect(session)
    mine = {e.signature for e in own if not e.noise}
    problems = [p for p in find_problems([*history, *own], min_tasks) if p["signature"] in mine]
    gaps = [p for p in problems if p["recurring"]]
    prompts = [e.text for e in session.events if e.kind == "user" and e.text.strip()]
    acted = [e for e in session.events if e.kind in ("tool", "model_error", "stopped")]
    if not acted:
        outcome = "no tool use recorded"
    elif acted[-1].kind == "stopped":
        outcome = "stopped by the owner"
    elif acted[-1].is_error and not read_failure(acted[-1]).noise:
        outcome = "ended on a failure"
    else:
        outcome = "ended without a failure"
    return {
        "session_id": session.task_id,
        "task": redact(prompts[0].strip())[:300] if prompts else "",
        "outcome": outcome,
        "tool_calls": sum(e.kind == "tool" for e in session.events),
        "failures": sum(not e.noise for e in own),
        "harmless": sum(e.noise for e in own),
        "problems": problems,
        "root_cause_hypotheses": [{"signature": p["signature"], "hypothesis": p["hypothesis"]} for p in problems],
        "missing_capabilities": [p["signature"] for p in gaps if p["class"] == CAPABILITY],
        "lessons": list(dict.fromkeys(p["lesson"] for p in problems)),
        "reusable_knowledge": reusable(session),
        "evidence": [e.id for e in own],
        "proposed_improvements": [draft(p) for p in gaps if not p["owner"]],
        "confidence": max((p["confidence"] for p in gaps), default=0.0),
        "expected_benefit": list(dict.fromkeys(advice(p["signature"])["benefit"] for p in gaps)),
    }


FOR_OWNER = "Only the owner can fix this one, so it is never proposed. Tell the owner about it. AEF lists it under “Yours to fix”, with a suggestion."


def draft(problem: dict[str, Any]) -> dict[str, Any]:
    """A backlog entry with every field. Refuses anything that is not recurring."""
    if not problem["recurring"] or len(problem["tasks"]) < MIN_TASKS:
        raise ValueError("Not recurring: a proposal needs the same failure in at least two distinct tasks.")
    if problem["owner"]:
        raise ValueError(FOR_OWNER)
    text = advice(problem["signature"])
    frequency = len(problem["tasks"])
    return {
        "kind": "improvement",
        "signature": problem["signature"],
        "title": text["title"],
        "class": problem["class"],
        "problem": f"Seen in {frequency} separate sessions, {problem['occurrences']} times in total.",
        "hypothesis": text["cause"],
        "solution": text["fix"],
        "benefit": text["benefit"],
        "lesson": text["lesson"],
        "type": text["type"],
        "origin": problem["tasks"][0],
        "tasks": problem["tasks"],
        "evidence": problem["evidence"],
        "frequency": frequency,
        "reusability": text["reuse"],
        "complexity": text["complexity"],
        "risk": text["risk"],
        "confidence": problem["confidence"],
        "dependencies": [],
        "approval_level": 3 if text["type"] == "capability" else 2,
        "author": "rules",
    }


def priority(content: dict[str, Any]) -> float:
    """Frequency times reusability times confidence, divided by complexity plus risk."""
    return round(content["frequency"] * content["reusability"] * content["confidence"] / (content["complexity"] + content["risk"]), 2)
