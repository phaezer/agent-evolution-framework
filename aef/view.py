"""What the owner reads before signing, in words. The page and the terminal view both show this, so they can never say different things."""

from __future__ import annotations

import json
from datetime import datetime
from typing import Any

WORDS = {
    "mcp-install": "This exact version may be downloaded, built and tried in a closed container. Your agent may correct the test calls if the server has no network, folders or secrets. It cannot use the server until you approve a second time.",
    "mcp": "Your agent can use these tools, in Pi from your next message and in Claude Code from its next session, with exactly the permissions shown. Revoking stops them at the next call.",
    "skill": "This exact text goes into use in your next session. Revoking brings back the version before it.",
    "improvement": "This allows work on the idea. Nothing is installed or changed.",
    "knowledge": "From now on the agent is told this as approved knowledge.",
    "consolidation": "This statement stands in for the memories listed. Revoking brings them back.",
    "prune": "These memories are no longer used. Revoking brings them back.",
    "configuration": "These settings take effect right away.",
}
ACTIONS = {"proposed": ("approve", "reject"), "approved": ("revoke",)}
VERBS = {
    "approve": "You approved",
    "reject": "You rejected",
    "revoke": "You revoked",
    "proposal filed": "Proposed",
    "sessions read": "Sessions read",
    "key created": "You made your owner key",
    "experience stored": "The agent stored a note",
    "skill tested": "Skill tested",
    "servers searched": "Searched for a server",
    "server tested": "Server tested",
    "test calls corrected": "The agent corrected test calls",
    "passkey added": "Passkey added",
    "passkey removed": "Passkey removed",
    "passphrase changed": "Passphrase changed",
}
MEMORY = {"experience": "Experiences", "capability": "Recurring problems", "skill": "Skills found", "knowledge": "Approved knowledge"}


def many(n: int, one: str) -> str:
    return f"{n} {one}{'' if n == 1 else 's'}"


def day(iso: str) -> str:
    at = datetime.fromisoformat(iso)
    at = at.astimezone() if at.tzinfo else at
    return f"{at:%b} {at.day}, {at.year}"


def _capital(text: str) -> str:
    return text[:1].upper() + text[1:]


def _call(call: dict[str, Any]) -> str:
    return f"{call['tool']} {json.dumps(call['arguments'], ensure_ascii=False, separators=(',', ':'))}"


def _state(p: dict[str, Any]) -> str:
    return "Waiting" if p["status"] == "proposed" else _capital(p["status"])


# The first screen


def overview(data: dict[str, Any], drawn: int = 60) -> dict[str, Any]:
    """The words for service.overview(). `drawn` is how many sessions fit in the chart."""
    recurring = [p for p in data["problems"] if p["recurring"]]
    once = len(data["problems"]) - len(recurring)
    total = len(data["sessions"])
    if not total:
        headline = ["No sessions read yet.", ""]
        subline = "Run: aef ingest. It reads your agent's session files and changes none of them."
    else:
        again = f"{many(len(recurring), 'problem')} {'keeps' if len(recurring) == 1 else 'keep'} coming back." if recurring else "Nothing keeps coming back."
        headline = [f"{many(data['failures'], 'failure')} on record. ", again] if data["failures"] else ["No failures on record.", ""]
        subline = f"Read from {many(total, 'session')} of your coding agents. " + (f"{many(once, 'other failure')} happened in one session only, so nothing is proposed for {'it' if once == 1 else 'them'}." if once else "")
    links = {p["signature"]: p["id"] for p in data["proposals"] if p["author"] == "rules" and "signature" in p}
    titles = {p["id"]: p["title"] for p in data["proposals"]}
    key = data["key"]
    return {
        "headline": headline,
        "subline": subline,
        "chartnote": ("Each block is one session, oldest on the left." + (f" The latest {drawn} of {total} are drawn." if total > drawn else "")) if total else "",
        "rows": [
            {"title": p["title"], "count": many(len(p["tasks"]), "session"), "recurring": p["recurring"], "tasks": p["tasks"], "proposal": links.get(p["signature"]) if p["recurring"] else None}
            for p in sorted(data["problems"], key=lambda p: not p["recurring"])
        ],
        "proposals": [{"id": p["id"], "title": p["title"], "state": _state(p), "short": p.get("problem") or p.get("statement") or p.get("reason") or ""} for p in data["proposals"]],
        "skills": [[f"{s['name']}, version {s['version']}", _skill_use(s["performance"])] for s in data["skills"]] or [["None yet. Only skills you approve appear here.", ""]],
        "servers": [[f"{s['name']}, version {s['version']}", _server_use(s)] for s in data["servers"]] or [["None yet. Only servers you approve appear here.", ""]],
        "knowledge": [[k["statement"], ""] for k in data["knowledge"]] or [["None yet. Only facts you approve appear here.", ""]],
        "memory": [[name, data["memory"].get(kind, 0)] for kind, name in MEMORY.items()],
        "activity": [[_activity(a, titles), a["at"]] for a in data["audit"]],
        "integrity": "The record was altered" if data["integrity"] else f"Record intact. Key {key['fingerprint']}" if key else "Record intact. No owner key yet",
    }


def _skill_use(seen: dict[str, Any]) -> str:
    before, after = seen["before"], seen["after"]
    if not seen["failure"]:
        return ""
    since = f"{after['with_the_failure']} of {after['sessions']} since" if after["sessions"] else "no sessions since"
    return f"The failure behind it: in {before['with_the_failure']} of {many(before['sessions'], 'session')} before, {since}."


def _server_use(server: dict[str, Any]) -> str:
    seen = server["performance"]
    if server["missing_secrets"]:
        return f"Needs a secret first. Run: aef server secret {server['missing_secrets'][0]}"
    return f"{many(seen['calls'], 'call')}, {seen['failed']} failed, usually {seen['median_ms']} ms." if seen["calls"] else "Not used yet."


def _activity(record: dict[str, Any], titles: dict[str, str]) -> str:
    detail = record["detail"]
    about = titles.get(detail["proposal"], detail["proposal"]) if detail.get("proposal") else detail.get("server") or detail.get("query")
    return f"{VERBS.get(record['action'], record['action'])}{f': {about}' if about else ''}"


# One proposal


def card(p: dict[str, Any]) -> dict[str, Any]:
    """The words for service.proposal(): facts as [name, value], proof as headings and boxes, and what each decision does."""
    return {"state": _state(p), "facts": [[name, value] for name, value in _facts(p) if value], "proof": _proof(p), "actions": [_action(p, action) for action in ACTIONS.get(p["status"], ())]}


def _action(p: dict[str, Any], action: str) -> dict[str, str]:
    if action == "reject":
        text = "It is not proposed again. This cannot be undone."
    elif action == "revoke":
        text = "The approval ends and its effect is undone. This cannot be undone."
    elif p.get("action") == "remove":
        text = "The agent stops using this server at its next call. Revoking brings it back."
    elif p.get("action") == "deprecate":
        text = "The agent stops using this skill. Revoking brings it back."
    else:
        text = WORDS[p["kind"]]
    return {"action": action, "label": _capital(action), "head": f"{_capital(action)}: {p['title']}", "text": text}


def rights(permissions: dict[str, Any]) -> str:
    folders, secrets = permissions["folders"], permissions["secrets"]
    return "; ".join([
        "The internet, and through it your local network and programs on this machine" if permissions["network"] else "No network",
        *(f"{'Read and change' if f['write'] else 'Read'} {f['path']}" for f in folders),
        *([] if folders else ["no folders of yours"]),
        f"the secrets {', '.join(secrets)}" if secrets else "no secrets",
    ]) + "."  # fmt: skip


def _trial(trials: list[dict[str, Any]]) -> str:
    if not trials:
        return "Not tested yet. You would be approving it on its text alone."
    newest = trials[0]
    if not newest["intact"]:
        return "The stored result was altered. Do not rely on it."
    s = newest["summary"]
    words = {"better": "Better than today", "worse": "Worse than today", "no difference": "No difference from today", "unfinished": "The test did not finish"}[s["result"]]
    lost = f" {many(s['not_counted'], 'run')} could not be counted." if s["not_counted"] else ""
    return f"{words}. Passed {s['after']['passed']} of {many(s['after']['runs'], 'run')} with it, {s['before']['passed']} of {s['before']['runs']} without this change.{lost} Model: {newest['model']}."


def _facts(p: dict[str, Any]) -> list[tuple[str, str | None]]:
    decided = p.get("decided")
    return [
        *_about(p),
        ("Written by", {"agent": "The agent, in its own words", "rules": "Fixed rules, no model", "owner": "You", "cli": "Someone at the command line"}[p["author"]]),
        ("Your decision", f"{_capital(p['status'])} on {day(decided['at'])}" + (f". {decided['reason']}" if decided["reason"] else "") if decided else None),
    ]


def _about(p: dict[str, Any]) -> list[tuple[str, str | None]]:
    match p["kind"]:
        case "improvement":
            return [
                ("What to do about it", p["solution"]),
                ("Likely cause, not proven", p.get("hypothesis")),
                ("What you gain", p["benefit"]),
                ("Kind of problem", _capital(p["class"])),
                ("Confidence", f"{int(p['confidence'] * 100 + 0.5)}%, from {many(p['frequency'], 'separate session')}"),
            ]
        case "skill":
            return [
                ("Why", p["reason"]),
                ("When the agent uses it", p["description"]),
                ("Needs", ", ".join(p["dependencies"])),
                ("Version", str(p["skill_version"])),
                ("Test result", None if p["action"] == "deprecate" else _trial(p["trials"])),
            ]
        case "mcp-install":
            e, s = p["evaluation"], p["source"]
            advice = {"avoid": "Avoid it", "look closely": "Look closely", "no concerns found": "No concerns found. That is not proof that it is safe."}[e["advice"]]
            code = e["repository"]
            stars = f", {many(code['stars'], 'star')}, last change {day(code['last_change'])}" if "stars" in code else ""
            return [
                ("Why", p["reason"]),
                ("What it is", f"{s['identifier']} {s['version']}, from {({'pypi': 'PyPI', 'npm': 'npm'})[s['registry']]}"),
                ("Fixed checks say", advice + (f": {', '.join(e['concerns'])}." if e["concerns"] else "")),
                ("Released", e["released"]),
                ("License", e["license"]),
                ("Source", code["url"] + stars if code.get("url") else None),
                ("In the test it may use", rights(p["permissions"])),
                ("What else was considered", p["alternatives"]),
                ("Recorded need", None if p["evidence"] else "No recorded failure shows a need for it"),
            ]
        case "mcp":
            return [("Why", p["reason"]), *([] if p["action"] == "remove" else _server(p)), ("Version", str(p["server_version"]))]
        case _:
            return [
                ("Statement", p.get("statement")),
                ("Reason", p.get("reason")),
                ("Replaces", p.get("replaces")),
                ("New settings", ", ".join(f"{k} = {v}" for k, v in (p.get("config") or {}).items())),
            ]


def _server(p: dict[str, Any]) -> list[tuple[str, str | None]]:
    source, holes, packages = p["source"], p["vulnerabilities"], p["packages"]
    untried = ", without the network it asks for" if p["permissions"]["network"] and not p["tested_with_network"] else ""
    return [
        ("It may use", rights(p["permissions"])),
        ("Where", ", ".join({"pi": "Pi", "claude-code": "Claude Code"}[h] for h in p["hosts"])),
        ("Made by", "The agent. The code is shown here." if source["type"] == "custom" else f"{source['identifier']} {source['version']}"),
        ("Test result", f"{sum(r['passed'] for r in p['runs'])} of {many(len(p['runs']), 'test call')} passed in a container{untried}."),
        ("Test calls", "Changed by the agent after you allowed the download. Compare both versions shown here." if p.get("first_calls") else None),
        ("Known security holes", f"{len(holes)} in its {len(packages)} packages: {', '.join(f'{v["package"]} {v["version"]} ({v["id"]})' for v in holes[:5])}" if holes else f"None known in its {many(len(packages), 'package')}"),
        ("Warning", " ".join(p["warnings"])),
        ("Its own code", ", ".join(f"{i['what']} ({i['times']}×, first in {i['first']})" for i in p["inspection"])),
        ("What else was considered", p["alternatives"]),
    ]


def _proof(p: dict[str, Any]) -> list[dict[str, Any]]:
    """Headings as {head}, and boxes as {texts: [[look, text]], note, check, good}. Look is cmd for a command, whole for a long text."""
    out: list[dict[str, Any]] = []

    def head(text: str) -> None:
        out.append({"head": text})

    def box(text: str, look: str = "", *more: tuple[str, str], note: str = "") -> None:
        out.append({"texts": [[look, text], *map(list, more)], "note": note, "check": "", "good": True})

    if p["kind"] == "skill":
        if p["difference"]:
            head("What changes")
            box(p["difference"])
        head("The exact text you sign")
        box(p["text"], "whole")
        head(many(len(p["tests"]), "test"))
        for t in p["tests"]:
            box(f"{t['name']}\n\n{t['prompt']}", "", ("cmd", t["check"]))
    if p["kind"] == "mcp" and p["action"] != "remove":
        if p["difference"]:
            head("What changes")
            box(p["difference"], "whole")
        head(f"{many(len(p['tools']), 'tool')} the agent gets")
        for t in p["tools"]:
            rest = {k: v for k, v in t.items() if k not in ("name", "description", "_meta")}
            box(f"{t['name']}\n\n{t.get('description') or ''}\n\n{json.dumps(rest, indent=2, ensure_ascii=False)}", "whole")
        head("Test calls")
        for r in p["runs"]:
            box(_call(r), "cmd", ("", r["answer"]), note=f"{'Passed' if r['passed'] else 'Failed'}: the answer must contain “{r['expect']}”.")
        if p.get("first_calls"):
            head("The test calls you allowed first")
            for c in p["first_calls"]:
                box(f"{_call(c)}\nmust contain: {c['expect']}", "cmd")
        if p["source"]["type"] == "custom":
            head("The exact code you sign")
            box(p["source"]["code"], "whole")
        head("How it starts")
        box(" ".join([*p["command"], *p["arguments"]]), "cmd")
        box(f"Image {p['image']}")
    if p["kind"] == "mcp-install":
        head("What the test will call")
        for c in p["calls"]:
            box(_call(c), "cmd")
        if p["arguments"]:
            head("Start arguments")
            box(" ".join(p["arguments"]), "cmd")
        if p["evaluation"]["dependencies"]:
            head("It brings along")
            box(", ".join(p["evaluation"]["dependencies"]))
    if p["proof"]:
        head(f"Proof: the latest {len(p['proof'])} of {len(p['evidence'])}" if len(p["evidence"]) > len(p["proof"]) else f"Proof: {many(len(p['proof']), 'recorded failure')}")
    for e in p["proof"]:
        good = e["source"] == "matches the session file"
        texts = ([["cmd", e["command"]]] if e["command"] else []) + [["", e["excerpt"] or "(no output)"]]
        out.append({"texts": texts, "note": f"{day(e['started_at'])}, {e['path'].split('/')[-1]} line {e['line']}. ", "check": f"{'Checked: it' if good else 'Warning: this'} {e['source']}.", "good": good})
    for m in p["remembered"]:
        box(f"{m['id']}\n{m['title']}\n{m['body']}")
    return out
