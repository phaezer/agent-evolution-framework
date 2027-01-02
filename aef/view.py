"""What the owner reads before signing, in words. The page and the terminal view both show this, so they can never say different things."""

from __future__ import annotations

import json
import unicodedata
from datetime import datetime
from typing import Any

from aef.core.reflection import engine

HOST_NAMES = {"pi": "Pi", "claude-code": "Claude Code", "opencode": "OpenCode", "github-copilot-chat": "GitHub Copilot Chat"}

WORDS = {
    "mcp-install": "This exact version may be downloaded, built and tried in a closed container. Your agent may correct the test calls if the server has no network, folders or secrets. It cannot use the server until you approve a second time.",
    "mcp": "Your agent can use these tools, in Pi from your next message and in the other agents from their next session, with exactly the permissions shown. Revoking stops them at the next call.",
    "skill": "This exact text goes into use in your next session. Revoking brings back the version before it.",
    "benchmark": "New texts for this skill are judged by these tests from now on. Nothing your agent uses changes.",
    "improvement": "You agree that this is worth fixing. Nothing is installed or changed, and nothing is fixed yet.",
    "knowledge": "From now on the agent is told this as approved knowledge.",
    "consolidation": "This statement stands in for the memories listed. Revoking brings them back.",
    "prune": "These memories are no longer used. Revoking brings them back.",
    "configuration": "These settings take effect right away.",
    "history": "New methods are judged on exactly these past sessions from now on. Nothing your agent uses changes.",
    "method": "This exact code makes this choice from now on, in a closed container without network or files. It can only pick from failures already on record. If it fails, the built-in way steps in. Revoking brings back the way before it.",
}
# What each kind is called, what its buttons call it, and what approving it does, in a few words. True means that approving puts something to use.
KINDS = {
    "improvement": ("Idea", "idea", "Installs nothing. The fix still has to be made.", False),
    "skill": ("Skill", "skill", "Your agent uses it from the next session.", True),
    "mcp-install": ("MCP server to test", "server test", "Allows a test only. Your agent cannot use it yet.", False),
    "mcp": ("MCP server to use", "server", "Your agent gets its tools.", True),
    "knowledge": ("Fact", "fact", "Your agent is told this as true.", True),
    "consolidation": ("Memory merge", "memory merge", "One statement replaces several memories.", True),
    "prune": ("Memory removal", "memory removal", "These memories are no longer used.", True),
    "configuration": ("Settings", "settings", "AEF uses them right away.", True),
    "benchmark": ("Tests for a skill", "tests", "Used only to compare versions of the skill.", False),
    "history": ("Past sessions to judge on", "history", "Used only to compare methods.", False),
    "method": ("AEF's own method", "method", "AEF makes this choice with it from now on.", True),
}
ENDINGS = {
    "deprecate": ("Skill to stop using", "skill removal", "Your agent stops using it.", True),
    "remove": ("MCP server to remove", "server removal", "Your agent loses its tools.", True),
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
    "experiment finished": "Experiment finished",
    "passkey added": "Passkey added",
    "passkey removed": "Passkey removed",
    "passphrase changed": "Passphrase changed",
}
MEMORY = {"experience": "Experiences", "capability": "Recurring problems", "skill": "Skills found", "knowledge": "Approved knowledge"}


def safe(text: object) -> str:
    """Recorded text is untrusted. Characters that could steer the terminal or hide something are shown by their number."""
    return "".join(f"<U+{ord(c):04X}>" if unicodedata.category(c) in ("Cc", "Cf", "Co", "Cs", "Zl", "Zp") and c != "\n" else c for c in str(text).replace("\r\n", "\n").expandtabs(4))


def many(n: int, one: str) -> str:
    return f"{n} {one}{'' if n == 1 else 's'}"


def day(iso: str) -> str:
    at = datetime.fromisoformat(iso)
    at = at.astimezone() if at.tzinfo else at
    return f"{at:%b} {at.day}, {at.year}"


def _capital(text: str) -> str:
    return text[:1].upper() + text[1:]


def _lower(text: str) -> str:
    return text[:1].lower() + text[1:]


def todo(items: list[dict[str, Any]]) -> list[dict[str, Any]]:
    """The words for service.todo(): what an agent can do after an approval, with the message for it."""
    found = []
    for p in items:
        after = following(p)
        if after and after["message"]:
            found.append({
                "id": p["id"],
                "label": kind(p)["label"],
                "title": safe(p["title"]),
                "facts": [[name, safe(value)] for name, value in _facts(p) if value],
                "filed": [f"{kind(q)['label']} {q['id']}, {_lower(_state(q))}: {safe(q['title'])}" for q in p["filed"]],
                "steps": [safe(step).replace("the message below", "this message") for step in after["steps"]],
                "message": safe(after["message"]),
            })  # fmt: skip
    return sorted(found, key=lambda a: bool(a["filed"]))


def todo_text(item: dict[str, Any]) -> str:
    """One of them as plain text."""
    lines = [f"{item['label']}: {item['title']}", f"Approved, {item['id']}", ""]
    lines += [f"{name}: {value}" for name, value in item["facts"]]
    if item["filed"]:
        lines += ["", "Already filed for the same failures:", *(f"- {filed}" for filed in item["filed"])]
    return "\n".join([*lines, "", "What happens next:", *(f"{n}. {step}" for n, step in enumerate(item["steps"], 1)), "", "Message for the agent:", item["message"]])


def _call(call: dict[str, Any]) -> str:
    return f"{call['tool']} {json.dumps(call['arguments'], ensure_ascii=False, separators=(',', ':'))}"


def kind(p: dict[str, Any]) -> dict[str, Any]:
    """What sort of thing the owner is asked to approve."""
    label, noun, effect, live = ENDINGS.get(p.get("action") or "") or KINDS[p["kind"]]
    if p["status"] in ("rejected", "revoked"):
        effect = ""
    elif p["status"] == "approved" and p["kind"] == "improvement":
        effect = "Open it to see how the fix gets made."
    return {"label": label, "noun": noun, "effect": effect, "live": live}


def _state(p: dict[str, Any]) -> str:
    return "Waiting" if p["status"] == "proposed" else _capital(p["status"])


# The first screen


def overview(data: dict[str, Any], drawn: int = 60) -> dict[str, Any]:
    """The words for service.overview(). `drawn` is how many sessions fit in the chart."""
    mine = yours(data["problems"])
    ongoing = sum(not p["quiet"] for p in mine)
    listed = [p for p in data["problems"] if not (p["recurring"] and p["owner"])]
    recurring = [p for p in listed if p["recurring"]]
    once = len(listed) - len(recurring)
    total = len(data["sessions"])
    if not total:
        headline = ["No sessions read yet.", ""]
        subline = "Run: aef ingest. It reads your agent's session files and changes none of them."
    else:
        again = f"{many(len(recurring), 'problem')} {'keeps' if len(recurring) == 1 else 'keep'} coming back." if recurring else f"{many(ongoing, 'problem')} only you can fix." if ongoing else "Nothing keeps coming back."
        headline = [f"{many(data['failures'], 'failure')} on record. ", again] if data["failures"] else ["No failures on record.", ""]
        subline = f"Read from {many(total, 'session')} of your coding agents. " + (f"{many(once, 'other failure')} happened in one session only, so nothing is proposed for {'it' if once == 1 else 'them'}." if once else "")
        if recurring and ongoing:
            subline = f"{subline.rstrip()} {many(ongoing, 'more problem')} {'is' if ongoing == 1 else 'are'} yours to fix."
    links = {p["signature"]: p["id"] for p in data["proposals"] if p["author"] == "rules" and "signature" in p}
    titles = {p["id"]: p["title"] for p in data["proposals"]}
    key = data["key"]
    return {
        "headline": headline,
        "subline": subline,
        "chartnote": ("Each block is one session, oldest on the left." + (f" The latest {drawn} of {total} are drawn." if total > drawn else "")) if total else "",
        "rows": [
            {"title": p["title"], "count": many(len(p["tasks"]), "session"), "recurring": p["recurring"], "tasks": p["tasks"], "proposal": links.get(p["signature"]) if p["recurring"] else None}
            for p in sorted(listed, key=lambda p: not p["recurring"])
        ],
        "yours": mine,
        "yoursnote": YOURS if mine else "Nothing here. A problem appears when the same failure shows up in two separate sessions and no agent can fix it, such as being logged out.",
        "proposals": [{"id": p["id"], "title": p["title"], "kind": kind(p), "state": _state(p), "short": p.get("problem") or p.get("statement") or p.get("reason") or ""} for p in data["proposals"]],
        "skills": [[f"{s['name']}, version {s['version']}", _skill_use(s["performance"])] for s in data["skills"]] or [["None yet. Only skills you approve appear here.", ""]],
        "servers": [[f"{s['name']}, version {s['version']}", _server_use(s)] for s in data["servers"]] or [["None yet. Only servers you approve appear here.", ""]],
        "knowledge": [[k["statement"], ""] for k in data["knowledge"]] or [["None yet. Only facts you approve appear here.", ""]],
        "results": results(data.get("report")),
        "memory": [[name, data["memory"].get(kind, 0)] for kind, name in MEMORY.items()],
        "activity": [[_activity(a, titles), a["at"]] for a in data["audit"]],
        "integrity": "The record was altered" if data["integrity"] else f"Record intact. Key {key['fingerprint']}" if key else "Record intact. No owner key yet",
    }


YOURS = (
    "AEF cannot fix these, and neither can your agent. AEF keeps the record and suggests what you can do. There is nothing to approve. "
    f"One is marked “No longer seen” by itself after {engine.QUIET_SESSIONS} later sessions without the error, or {engine.QUIET_DAYS} days. If the error returns, so does the problem."
)


def _logged(e: dict[str, Any]) -> dict[str, Any]:
    texts = ([["cmd", e["command"]]] if e["command"] else []) + [["", e["excerpt"] or "(no output)"]]
    return {"texts": texts, "note": f"{day(e['started_at'])}, {e['path'].split('/')[-1]} line {e['line']}. ", "check": "", "good": True}


def yours(problems: list[dict[str, Any]]) -> list[dict[str, Any]]:
    """Recurring problems only the owner can fix. Those that still happen come first."""
    found = []
    for p in problems:
        if not (p["recurring"] and p["owner"]):
            continue
        host = HOST_NAMES.get(p["last_host"]) or str(p["last_host"])
        later = many(p["since"], f"later {host} session") + (f" that used {p['program']}" if p["program"] else "")
        found.append({
            "title": p["title"],
            "quiet": p["quiet"],
            "state": "No longer seen" if p["quiet"] else "Still happening",
            "count": many(len(p["tasks"]), "session"),
            "seen": f"{many(p['occurrences'], 'time')} in {many(len(p['tasks']), 'session')}. Last on {day(p['last_seen'])} in {host}. " + (f"Not seen in {later}." if p["since"] else f"There is no later {host} session{f' that used {p["program"]}' if p['program'] else ''}, so nobody knows yet whether it is gone."),
            "suggestion": p["suggestion"],
            "tasks": p["tasks"],
            "log": [_logged(e) for e in p["latest"]],
        })  # fmt: skip
    return sorted(found, key=lambda p: p["quiet"])


VERDICTS = {
    "better": "The failure behind it shows up less",
    "better, could be luck": "The failure behind it shows up less, but that could be luck",
    "no change": "The failure behind it shows up as often as before",
    "worse": "The failure behind it shows up more. Consider revoking this",
    "too early": "Too early to say",
    "no failure to follow": "No recorded failure is tied to it, so only the sessions can be compared",
}


def effect(e: dict[str, Any]) -> str:
    """What happened after one approval. Counts from different tasks, never called proof."""
    before, after = e["counts"]["before"], e["counts"]["after"]
    text = VERDICTS[e["verdict"]] + "."
    if e["failure"]:
        text += f" In {before['with_the_failure']} of {many(before['sessions'], 'session')} before, {after['with_the_failure']} of {after['sessions']} since."
    a, b = e["metrics"]["before"]["call_success_rate"], e["metrics"]["after"]["call_success_rate"]
    if a is not None and b is not None:
        text += f" Tool calls that worked: {a:.0%} before, {b:.0%} since."
    return text + (" A newer version has replaced it." if e["replaced"] else "")


def arm(label: str, a: dict[str, Any], kind: str) -> str:
    """One candidate of an experiment in one line."""
    result = a.get("result")
    if kind == "method":
        said = f"{a['useful']} of {many(a['notes'], 'pick')} then really happened again, out of {a['possible']} at best"
    elif kind == "configuration":
        said = f"{a['useful']} of {many(a['notes'], 'note')} named a failure that then happened, out of {a['possible']} that could be foreseen"
    else:
        said = f"passed {a['passed']} of {many(a['runs'], 'run')}" + (f", {a['not_counted']} not counted" if a["not_counted"] else "")
        if a["runs"]:
            said += f", usually {a['seconds']:g} s, {a['tokens']:g} tokens, ${a['cost']:.3f}"
    sure = "" if a.get("clear", True) else ", but it could be luck"
    more = {"mixed": "Mixed, so it does not win", "unfinished": "It did not finish"}.get(result or "", _capital(result or "")) + (" than today" if result in ("better", "worse") else "")
    return f"{label}: {said}." + (f" {more}{sure}." if result else "") + (f" {a['note']}" if a.get("note") else "")


def trial(x: dict[str, Any]) -> str:
    if not x["intact"]:
        return "The stored result was altered. Do not rely on it."
    how = f"Model: {x['model']}. Benchmark version {x['benchmark']['version']}." if x["kind"] == "skill" else f"{many(x['summary']['arms']['today']['sessions'], 'past session')} replayed, without a model."
    if x["kind"] == "method":
        how = f"{many(x['summary']['arms']['today']['sessions'], 'past session')} from history version {x['history']['version']}, without a model. To win, a method must do better in the newer half and no worse in the older half."
    return "\n".join([how, *(arm(label, a, x["kind"]) for label, a in sorted(x["summary"]["arms"].items(), key=lambda item: (item[0] != "today", item[0])))])


def results(report: dict[str, Any] | None) -> list[dict[str, Any]]:
    """Lists of [text, more] under a heading."""
    if report is None:
        return []
    months = []
    for m in report["months"][:6]:
        said = [f"{m['call_success_rate']:.0%} of tool calls worked", f"{m['clean_end_rate']:.0%} ended without a failure", f"{m['corrections_per_session']:.1f} corrections and {m['repeats_per_session']:.1f} repeated calls per session"]
        usual = [f"{m['median_seconds']:g} s" if m["median_seconds"] else "", f"{m['median_tokens']:,.0f} tokens" if m["median_tokens"] else "", f"${m['median_cost']:.2f}" if m["median_cost"] else ""]
        if any(usual):
            said.append("usually " + ", ".join(filter(None, usual)))
        months.append([f"{m['month']}, {HOST_NAMES.get(m['host'], m['host'])}, {many(m['sessions'], 'session')}", "; ".join(said) + "."])
    experiments = []
    for x in report["experiments"]:
        about = {"skill": f"the skill {x['subject']}", "method": f"the method {x['subject']}"}.get(x["kind"], "the settings")
        winner = x["summary"]["winner"]
        experiments.append([f"{x['id']}: {about}, {f'{winner} won' if winner else 'nothing beat today'}", trial(x)])
    ways = [
        [m["about"], (f"Method version {m['version']}, approved by you." + (f" It did not work last time, so the built-in way stepped in: {m['problem']}" if m["problem"] else "")) if m["version"] else "The built-in way."]
        for m in report["methods"]
    ]
    h = report["history"]
    ways.append(
        [f"Methods are judged on {many(h['sessions'], 'past session')}", f"History version {h['version']}, {day(h['first'])} to {day(h['last'])}."] if h else ["No history signed yet", "Methods are only judged on past sessions you signed."]
    )
    return [
        {"head": "Sessions by month", "items": months or [["Nothing measured yet. Run: aef ingest", ""]]},
        {"head": "Did approved changes help?", "items": [[e["title"], effect(e)] for e in report["effects"]] or [["No approved change is in use yet.", ""]]},
        {"head": "Latest experiments", "items": experiments or [["None yet. An experiment compares new versions with what you use today.", ""]]},
        {"head": "Benchmarks you signed", "items": [[f"{b['skill']}, version {b['version']}", many(len(b["tests"]), "test")] for b in report["benchmarks"]] or [["None yet. Skill versions are only compared on tests you signed.", ""]]},
        {"head": "How this framework makes its own choices", "items": ways},
    ]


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
    about = titles.get(detail["proposal"], detail["proposal"]) if detail.get("proposal") else detail.get("server") or detail.get("query") or detail.get("about")
    return f"{VERBS.get(record['action'], record['action'])}{f': {about}' if about else ''}"


# One proposal


def card(p: dict[str, Any]) -> dict[str, Any]:
    """The words for service.proposal(): facts as [name, value], proof as headings and boxes, and what each decision does."""
    return {"kind": kind(p), "state": _state(p), "next": following(p), "facts": [[name, value] for name, value in _facts(p) if value], "proof": _proof(p), "actions": [_action(p, action) for action in ACTIONS.get(p["status"], ())]}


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
    label = f"{_capital(action)} {kind(p)['noun']}"
    return {"action": action, "label": label, "head": f"{label}: {p['title']}", "text": text}


def following(p: dict[str, Any]) -> dict[str, Any] | None:
    """What the owner does after approving: steps, and a message for the agent when it has work to do. AEF starts none of this by itself."""
    if p["status"] not in ("proposed", "approved"):
        return None
    approved = p["status"] == "approved"
    steps, message = _steps(p, "Send your agent the message below." if approved else "Send your agent the message that appears here after you approve.")
    return {"head": "What to do now" if approved else "If you approve", "steps": steps if approved else [_action(p, "approve")["text"], *steps], "message": message if approved else ""}


def _steps(p: dict[str, Any], send: str) -> tuple[list[str], str]:
    nothing = "You have nothing more to do."
    match p["kind"]:
        case "improvement":
            return _carry_out(p, send)
        case "mcp-install":
            return [
                f"{send} It then tests the server in a closed container.",
                "If the test passes, it files a second proposal, “MCP server to use”. Your agent gets the tools only when you approve that one too.",
            ], f"I approved {p['id']}. Test the server {p['server']} with test_mcp_server. If it passes, propose it with propose_mcp_registration."
        case "mcp" if p["action"] != "remove" and p["permissions"]["secrets"]:
            return [f"Give it its secret, unless you did before. In a terminal, run: aef server secret {name}" for name in p["permissions"]["secrets"]], ""
        case "skill" if p["action"] != "deprecate":
            return [f"{nothing} Only Pi loads approved skills. After five more sessions, this shows whether it helped: aef effect {p['id']}"], ""
        case "benchmark":
            return [f"Nothing is compared until you ask for it. {send} Comparing costs model usage."], (
                f"I approved the tests in {p['id']}. Write better versions of the skill {p['skill']} and compare them with compare_skill_candidates. Ask me first which model to use, because it costs money."
            )
        case "history":
            return [f"Nothing is compared until you ask for it. {send} Comparing is free."], (
                f"I approved the history in {p['id']}. Write better methods for AEF and compare them with compare_methods. Propose a winner with promote_candidate."
            )
        case _:
            return [nothing], ""


def _carry_out(p: dict[str, Any], send: str) -> tuple[list[str], str]:
    """Who makes the fix depends on what the fix is. The agent's own ideas can be anything, so there the owner looks first."""
    again = "To see whether it worked, look at the failures by session later. This one should stop showing up."
    start = f"I approved the AEF idea {p['id']}, “{p['title']}”. Look it up with list_improvement_proposals and read its failures with review_past_failures. "
    fact = "file it as a fact with update_knowledge, and tell me when it waits for my approval."
    if p["author"] == "agent":
        return [
            "Read “What to do about it”. If only you can do that, such as installing a program or logging in, do it. Then you are done.",
            f"Otherwise: {_lower(send)} It makes the fix and files it as a new proposal.",
            "Approve that new proposal. Only then is the fix in use.",
            again,
        ], start + "Carry out the solution it names with the AEF tools: create_skill for a way of working, update_knowledge for a fact, discover_mcp for a missing tool. If it needs something only I can do, tell me exactly what."
    match p["type"]:
        case "skill":
            return [f"{send} It writes a skill and files it as a new proposal.", "Read the skill and its test result, and approve it. Only then is the fix in use. Only Pi loads approved skills.", again], (
                start + "Then write a short skill that prevents them, with tests, and file it with create_skill. Ask me first which model to test it with, because tests cost money."
            )
        case "knowledge":
            return [
                f"{send} It writes down the fact and files it as a new proposal.",
                "Read the fact and approve it. Only then is the fix in use.",
                again,
            ], start + "Then write down in one or two sentences what you should know to prevent them, " + fact
        case "capability" if p["signature"].startswith("missing-command:"):
            return [
                "Install the program yourself. Then you are done, and can skip the next step.",
                f"Or, to do without it: {_lower(send)} It looks for a replacement and files that as a fact. Approve the fact to put it to use.",
                again,
            ], start + "I do not want to install the program. Find out what on this machine does the same job, " + fact
        case "capability":
            return [f"{send} It looks for a tool that does this job and files what it finds as a new proposal.", "Read that proposal and approve it. Only then is the fix in use.", again], (
                start + "If a tool you already have does the same job, file that as a fact with update_knowledge. If none does, look for an MCP server with discover_mcp and propose it with propose_mcp_installation."
            )
        case _:
            return [f"{send} It looks for the cause and files a fix as a new proposal.", "Read that proposal and approve it. An idea installs nothing, a skill or a fact is put to use.", again], (
                start + "Tell me what causes them. Then file a fix: create_skill for a way of working, update_knowledge for a fact, or tell me what I have to change myself."
            )


def rights(permissions: dict[str, Any]) -> str:
    folders, secrets = permissions["folders"], permissions["secrets"]
    return "; ".join([
        "The internet, and through it your local network and programs on this machine" if permissions["network"] else "No network",
        *(f"{'Read and change' if f['write'] else 'Read'} {f['path']}" for f in folders),
        *([] if folders else ["no folders of yours"]),
        f"the secrets {', '.join(secrets)}" if secrets else "no secrets",
        *(["a Chromium browser, which runs without its own protection, so only the container holds it back"] if permissions.get("browser") else []),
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
        ("Experiment", f"{p['candidate']} did better than today in {p['experiment']}. The numbers are shown here." if p.get("tried") else None),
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
                # pi-lens-ignore: unchecked-numeric-parse-python -- confidence is a number AEF worked out itself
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
        case "benchmark":
            return [("Why", p["reason"]), ("For the skill", p["skill"]), ("Version", str(p["benchmark_version"]))]
        case "history":
            return [("Why", p["reason"]), ("Sessions", f"{len(p['sessions'])}, from {day(p['first'])} to {day(p['last'])}"), ("Version", str(p["history_version"]))]
        case "method":
            return [
                ("Why", p["reason"]),
                ("What it chooses", p["title"].partition(": ")[2].capitalize()),
                ("What it may use", "Nothing but the question it is given: no network, no files, no secrets"),
                ("How many were tried", f"{many(p['tries'], 'candidate')} on the same past sessions. The more are tried, the likelier one wins by luck." if p["tries"] > 1 else None),
                ("Version", str(p["method_version"])),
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
        ("Where", ", ".join(HOST_NAMES.get(h) or str(h) for h in p["hosts"])),
        ("Made by", "The agent. The code is shown here." if source["type"] == "custom" else f"{source['identifier']} {source['version']}"),
        ("Test result", f"{sum(r['passed'] for r in p['runs'])} of {many(len(p['runs']), 'test call')} passed in a container{untried}."),
        ("Test calls", "Changed by the agent after you allowed the download. Compare both versions shown here." if p.get("first_calls") else None),
        ("Known security holes", f"{len(holes)} in its {len(packages)} packages: {', '.join(f'{v["package"]} {v["version"]} ({v["id"]})' for v in holes[:5])}" if holes else f"None known in its {many(len(packages), 'package')}"),
        ("Built on this machine", ", ".join(f"{b['name']} {b['version']}" for b in p.get("built") or []) + ". Their own code ran for that, without network." if p.get("built") else None),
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

    if p.get("tried"):
        head("The experiment behind it")
        box(trial(p["tried"]))
    if p["kind"] == "history":
        head("The sessions you sign")
        box("\n".join(p["sessions"]), "whole")
    if p["kind"] == "method":
        if p["difference"]:
            head("What changes")
            box(p["difference"], "whole")
        head("The exact code you sign")
        box(p["code"], "whole")
    if p["kind"] == "benchmark":
        for name, tests in (("The tests you sign", p["tests"]), ("The tests in use today", p["in_use"] if p["status"] == "proposed" else [])):
            if tests:
                head(name)
            for t in tests:
                files = "".join(f"\n\n{path}:\n{content}" for path, content in t["files"].items())
                box(f"{t['name']}\n\n{t['prompt']}{files}", "whole", ("cmd", t["check"]))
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
        out.append(_logged(e) | {"check": f"{'Checked: it' if good else 'Warning: this'} {e['source']}.", "good": good})
    for m in p["remembered"]:
        box(f"{m['id']}\n{m['title']}\n{m['body']}")
    return out
