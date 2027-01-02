"""The command line. Commands that decide something ask for the passphrase on the terminal and take it from nowhere else."""

from __future__ import annotations

import argparse
import errno
import getpass
import json
import os
import shutil
import signal
import socket
import sys
import tempfile
from importlib.metadata import version
from pathlib import Path
from typing import Any

from aef import container, install, page, slash, telemetry, view
from aef.adapters.registry import ADAPTERS
from aef.core.governance.decisions import IntegrityError
from aef.core.governance.keys import WrongPassphrase
from aef.core.meta.rules import SLOTS
from aef.service import Service


def _passphrase(prompt: str = "Passphrase: ") -> str:
    if not sys.stdin.isatty():
        raise RuntimeError("This needs a person at a terminal. Run it in a terminal of your own, or decide on the review page: aef ui up")
    return getpass.getpass(prompt)


def _new_key(service: Service) -> None:
    first = _passphrase("Choose a passphrase (10 or more characters): ")
    if first != _passphrase("Type it again: "):
        raise ValueError("The two did not match.")
    print(f"Owner key made. Fingerprint: {service.create_key(first)['fingerprint']}")


def _show(value: Any) -> None:
    print(json.dumps(value, indent=2, ensure_ascii=False, default=str))


def _todo(found: list[dict[str, Any]], only: str | None, as_json: bool) -> None:
    items = [item for item in found if only in (None, item["id"])]
    if only and not items:
        raise ValueError(f"{only} has no message for an agent. List what has one: aef todo")
    if as_json:
        _show(items[0] if only else items)
    elif only:
        print(view.todo_text(items[0]))
    else:
        for item in items:
            print(f"{item['id']}  {item['label']:<26} {item['title']}{'  (a fix was filed)' if item['filed'] else ''}")
        print("Show one with its message: aef todo <id>" if items else "No approved change waits for your agent.")


def _serve(service: Service, port: int) -> None:
    import uvicorn

    from aef.api.app import build

    # Browsers may take localhost as either address. Holding both keeps another program from answering on the free one.
    held = [socket.create_server(("127.0.0.1", port))]
    try:
        held.append(socket.create_server(("::1", port), family=socket.AF_INET6))
    except OSError as error:
        if error.errno not in (errno.EADDRNOTAVAIL, errno.EAFNOSUPPORT):  # This machine has no IPv6.
            raise
    print(f"Open http://localhost:{port}", flush=True)
    uvicorn.Server(uvicorn.Config(build(service, port), log_level="warning")).run(sockets=held)


def parser() -> argparse.ArgumentParser:
    main = argparse.ArgumentParser(prog="aef", description="Learn from what your coding agent really did.")
    main.add_argument("--version", action="version", version=f"aef {version('agent-evolution-framework')}")
    sub = main.add_subparsers(dest="command", required=True)
    sub.add_parser("up", help="start the database in Docker and set everything up")
    sub.add_parser("down", help="stop the review page and the database, the data stays")
    sub.add_parser("init", help="set up on a database server of your own (AEF_ADMIN_DSN)")
    sub.add_parser("key", help="make your owner key")
    ingest = sub.add_parser("ingest", help="read agent sessions and file what recurs")
    ingest.add_argument("--host", choices=list(ADAPTERS))
    ingest.add_argument("--file", type=Path)
    reflect = sub.add_parser("reflect", help="reflect on one session")
    reflect.add_argument("session")
    problems = sub.add_parser("problems", help="list what fails, recurring first")
    problems.add_argument("--json", action="store_true")
    recall = sub.add_parser("recall", help="print notes that fit a prompt, or nothing")
    recall.add_argument("--host", choices=list(ADAPTERS))
    recall.add_argument("prompt")
    search = sub.add_parser("search", help="search memory")
    search.add_argument("query")
    search.add_argument("--category", choices=["experience", "knowledge", "skill", "capability"])
    proposals = sub.add_parser("proposals", help="list proposals")
    proposals.add_argument("--json", action="store_true")
    show = sub.add_parser("show", help="show one proposal with its proof")
    show.add_argument("id")
    todo = sub.add_parser("todo", help="approved ideas, servers and skill tests that wait for your agent, with the message for it")
    todo.add_argument("id", nargs="?")
    todo.add_argument("--json", action="store_true")
    for name in ("approve", "reject", "revoke"):
        decide = sub.add_parser(name, help=f"{name} a proposal (asks for your passphrase)")
        decide.add_argument("id")
        decide.add_argument("--reason", default="")
    config = sub.add_parser("config", help="show the settings, or change one (asks for your passphrase)")
    config.add_argument("change", nargs="?", help="name=value")
    skill = sub.add_parser("skill", help="list, draft, test, compare and retire skills").add_subparsers(dest="action", required=True)
    skill.add_parser("list", help="skills in use and drafts")
    skill.add_parser("paths", help="print the folders a host may load")
    one = skill.add_parser("show", help="one skill with its tests, results and history")
    one.add_argument("name")
    one.add_argument("--version", type=int)
    for name, text in (("create", "draft a new skill"), ("modify", "draft a new version")):
        draft = skill.add_parser(name, help=text)
        draft.add_argument("file", type=Path, help="the SKILL.md")
        draft.add_argument("--tests", type=Path, required=name == "create", help="JSON list of {name, prompt, files, check}")
        draft.add_argument("--reason", required=True)
    test = skill.add_parser("test", help="run a draft's tests with and without it (uses a paid model)")
    test.add_argument("id")
    test.add_argument("--model", default=os.environ.get("AEF_TRIAL_MODEL"), help="provider/model")
    test.add_argument("--repeats", type=int, default=3)
    both = skill.add_parser("compare", help="compare two versions")
    both.add_argument("name")
    both.add_argument("first", type=int)
    both.add_argument("second", type=int)
    back = skill.add_parser("rollback", help="propose going back to an earlier version")
    back.add_argument("name")
    back.add_argument("version", type=int)
    back.add_argument("--reason", required=True)
    stop = skill.add_parser("deprecate", help="propose to stop using a skill")
    stop.add_argument("name")
    stop.add_argument("--reason", required=True)
    outside = sub.add_parser("server", help="find, test, run and remove MCP servers").add_subparsers(dest="action", required=True)
    outside.add_parser("list", help="servers in use, and how their calls went")
    names = outside.add_parser("names", help="print the servers a host may start, each with its version")
    names.add_argument("--host", choices=list(ADAPTERS), required=True)
    find = outside.add_parser("find", help="search the public registry")
    find.add_argument("query")
    judge = outside.add_parser("check", help="upkeep, license and known holes of a package")
    judge.add_argument("registry", choices=["pypi", "npm"])
    judge.add_argument("package")
    judge.add_argument("--version")
    attempt = outside.add_parser("test", help="build and try a draft or an allowed package in a container")
    attempt.add_argument("name")
    start = outside.add_parser("run", help="start an approved server on stdio (hosts use this)")
    start.add_argument("name")
    hidden = outside.add_parser("secret", help="store a secret that an approved server may get")
    hidden.add_argument("name")
    earlier = outside.add_parser("rollback", help="propose going back to an earlier version")
    earlier.add_argument("name")
    earlier.add_argument("version", type=int)
    earlier.add_argument("--reason", required=True)
    gone = outside.add_parser("remove", help="propose to stop using a server")
    gone.add_argument("name")
    gone.add_argument("--reason", required=True)
    outside.add_parser("sync", help="make the hosts list exactly the approved servers")
    report = sub.add_parser("report", help="how sessions went, whether approved changes helped, and experiments")
    report.add_argument("--json", action="store_true")
    effect = sub.add_parser("effect", help="sessions before and after one approved change")
    effect.add_argument("id")
    effect.add_argument("--json", action="store_true")
    bench = sub.add_parser("benchmark", help="the signed tests that skill versions are compared on").add_subparsers(dest="action", required=True)
    bench.add_parser("list", help="benchmarks in use")
    new = bench.add_parser("propose", help="propose the tests for a skill")
    new.add_argument("skill")
    new.add_argument("tests", type=Path, help="JSON list of {name, prompt, files, check}")
    new.add_argument("--reason", required=True)
    past = sub.add_parser("history", help="the signed past sessions that methods are judged on").add_subparsers(dest="action", required=True)
    past.add_parser("show", help="the history in use")
    past.add_parser("propose", help="propose every session older than a day").add_argument("--reason", required=True)
    sub.add_parser("methods", help="how AEF itself makes its choices now")
    lab = sub.add_parser("experiment", help="compare candidates with what is in use today").add_subparsers(dest="action", required=True)
    lab.add_parser("list", help="finished experiments, newest first")
    seen = lab.add_parser("show", help="one experiment with every run")
    seen.add_argument("id")
    texts = lab.add_parser("skill", help="run the signed benchmark with each candidate text (uses a paid model)")
    texts.add_argument("skill")
    texts.add_argument("files", type=Path, nargs="+", help="one SKILL.md text per candidate. The file name becomes its label")
    texts.add_argument("--model", default=os.environ.get("AEF_TRIAL_MODEL"), help="provider/model")
    texts.add_argument("--repeats", type=int, default=3)
    settings = lab.add_parser("settings", help="replay past sessions under other settings (free)")
    settings.add_argument("candidates", nargs="+", metavar="label:name=value,name=value")
    method = lab.add_parser("method", help="try new ways for AEF itself to choose, on the signed history (free)")
    method.add_argument("slot", choices=list(SLOTS), help="; ".join(f"{slot}: {about.lower()}" for slot, about in SLOTS.items()))
    method.add_argument("files", type=Path, nargs="+", help="one Python file per candidate with choose(case). The file name becomes its label")
    between = lab.add_parser("compare", help="the changed lines between two candidates")
    between.add_argument("id")
    between.add_argument("first")
    between.add_argument("second")
    promote = lab.add_parser("promote", help="propose a candidate that did better than today")
    promote.add_argument("id")
    promote.add_argument("candidate")
    promote.add_argument("--reason", required=True)
    promote.add_argument("--evidence", nargs="*", default=[], help="failures it solves (E-...), needed for a new skill")
    sub.add_parser("verify", help="check that nothing was altered")
    sub.add_parser("mcp", help="run the MCP server on stdio")
    sub.add_parser("extension", help="print where the Pi extension is")
    typed = sub.add_parser("slash", help="add the /aef command to your coding agents, or take it out")
    typed.add_argument("action", choices=["add", "remove"])
    typed.add_argument("hosts", nargs="+", choices=[host for host in ADAPTERS if host != "pi"], metavar="host", help="claude-code, opencode or github-copilot-chat. Pi has it from the extension")
    tui = sub.add_parser("tui", help="the review page in this terminal, for example over SSH")
    tui.add_argument("proposal", nargs="?", help="open this proposal first")
    ui = sub.add_parser("ui", help="start the review page in the background and open it, or stop it")
    ui.add_argument("action", nargs="?", choices=["up", "down", "serve"], default="up", help="up (default): start and open. down: stop. serve: run in this terminal")
    ui.add_argument("--port", type=int, help=f"default {page.PORT}")
    demo = sub.add_parser("demo", help="try it on made-up sessions, apart from your own data")
    demo.add_argument("--port", type=int, default=8378)
    return main


def _skill(args: argparse.Namespace, service: Service) -> None:
    skills = service.skills
    match args.action:
        case "list":
            for s in skills.list():
                print(f"{s['name']}  v{s['version']}  {s['status']}  {s.get('proposal', '')}".rstrip())
        case "paths":
            print("\n".join(str(path) for path in skills.paths()))
        case "show":
            _show(skills.read(args.name, args.version))
        case "create" | "modify":
            tests = _json(args.tests) if args.tests else None
            text = _read(args.file)
            # Anyone with a shell can run this, so the draft never claims to be the owner's.
            made = skills.create(text, tests or [], args.reason, [], author="cli") if args.action == "create" else skills.modify(text, args.reason, tests, author="cli")
            print(f"{made} is waiting. Test it: aef skill test {made} --model provider/model")
        case "test":
            from aef.trial import run_trial

            if not args.model:
                raise ValueError("Name the model with --model provider/model.")
            signal.signal(signal.SIGTERM, lambda *_: sys.exit(1))  # So that the container is removed then too.
            summary = run_trial(service, args.id, args.model, args.repeats, say=lambda text: print(text, flush=True))["summary"]
            print(f"Result: {summary['result']}. Passed {summary['after']['passed']} of {summary['after']['runs']} with the proposed text, {summary['before']['passed']} of {summary['before']['runs']} as it is today.")
            if os.environ.get("AEF_TRIAL_FOR_AGENT"):
                print(page.show(service.home, args.id))
        case "compare":
            _show(skills.compare(args.name, args.first, args.second))
        case "rollback":
            print(f"{skills.rollback(args.name, args.version, args.reason, 'cli')} is waiting for the owner.")
        case "deprecate":
            print(f"{skills.deprecate(args.name, args.reason, 'cli')} is waiting for the owner.")


def _read(file: Path) -> str:
    try:
        return file.read_text()
    except (OSError, UnicodeDecodeError) as error:
        raise ValueError(f"Cannot read {file}: {getattr(error, 'strerror', None) or 'it is not plain text'}.") from None


def _json(file: Path) -> Any:
    try:
        return json.loads(_read(file))
    except json.JSONDecodeError as error:
        raise ValueError(f"{file} is not valid JSON: {error}.") from None


def _settings(words: list[str]) -> dict[str, dict[str, Any]]:
    found: dict[str, dict[str, Any]] = {}
    for word in words:
        label, _, changes = word.partition(":")
        try:
            found[label] = {name: json.loads(value) for name, _, value in (change.partition("=") for change in changes.split(","))}
        except ValueError:
            raise ValueError("Write each candidate as label:name=number, such as strict:recall_min_score=0.5,recall_limit=2.") from None
    if len(found) != len(words):
        raise ValueError("Two candidates have the same label.")
    return found


def _files(files: list[Path]) -> dict[str, str]:
    found = {file.stem: _read(file) for file in files}
    if len(found) != len(files):
        raise ValueError("Two files have the same name.")
    return found


def _finished(x: dict[str, Any]) -> None:
    print(view.trial(x | {"intact": True}))
    winner = x["summary"]["winner"]
    print(f"{x['id']} is kept. " + (f'To propose the winner: aef experiment promote {x["id"]} {winner} --reason "..."' if winner else "Nothing beat what you use today."))


def _experiment(args: argparse.Namespace, service: Service) -> None:
    lab = service.experiments
    match args.action:
        case "list":
            for x in lab.list():
                print(f"{x['id']}  {x['at'][:10]}  {x['subject']}  winner: {x['summary']['winner'] or 'none'}{'' if x['intact'] else '  ALTERED'}")
        case "show":
            _show(lab.read(args.id))
        case "skill":
            if not args.model:
                raise ValueError("Name the model with --model provider/model.")
            signal.signal(signal.SIGTERM, lambda *_: sys.exit(1))  # So that the container is removed then too.
            candidates = _files(args.files)
            folder = Path(os.environ.get("AEF_CANDIDATES") or "/")
            if folder.parent == service.home and folder.name.startswith("candidates-"):
                # ast-grep-ignore: unchecked-throwing-call-python
                shutil.rmtree(folder, ignore_errors=True)  # The copies start_skill made. One left behind must not stop the run.
            _finished(lab.run_skill(args.skill, candidates, args.model, args.repeats, say=lambda text: print(text, flush=True)))
        case "settings":
            _finished(lab.run_settings(_settings(args.candidates)))
        case "method":
            signal.signal(signal.SIGTERM, lambda *_: sys.exit(1))
            _finished(service.methods.run(args.slot, _files(args.files)))
        case "compare":
            print(lab.compare(args.id, args.first, args.second))
        case "promote":
            print(f"{lab.promote(args.id, args.candidate, args.reason, args.evidence, 'cli')} is waiting for the owner.")


def _told(problems: list[str]) -> None:
    for problem in problems:
        print(f"Not done in {problem}. Try again with: aef server sync", file=sys.stderr)


def _server(args: argparse.Namespace, service: Service) -> int:
    servers = service.servers
    match args.action:
        case "list":
            _show(servers.list())
        case "names":
            print("\n".join(f"{name} {version}" for name, version in servers.names(args.host).items()))
        case "find":
            _show(servers.discover(args.query))
        case "check":
            _show(servers.evaluate(args.registry, args.package, args.version))
        case "test":
            signal.signal(signal.SIGTERM, lambda *_: sys.exit(1))  # So that the container is removed then too.
            try:
                done = servers.test(args.name, say=lambda text: print(text, flush=True))
            except (ValueError, RuntimeError) as error:
                servers.note_failure(args.name, str(error))
                raise
            print(f"{'Passed' if done['passed'] else 'Failed'}. {len(done['tools'])} tools, {len(done['packages'])} packages, {len(done['vulnerabilities'])} known security holes.")
        case "run":
            return servers.run(args.name)
        case "secret":
            servers.set_secret(args.name, _passphrase(f"Value of {args.name}: "))
            print(f"Stored. Only approved servers that ask for {args.name} get it.")
        case "rollback":
            print(f"{servers.rollback(args.name, args.version, args.reason, 'cli')} is waiting for the owner.")
        case "remove":
            print(f"{servers.remove(args.name, args.reason, 'cli')} is waiting for the owner.")
        case "sync":
            _told(problems := servers.sync())
            return 1 if problems else 0
    return 0


def _ui(args: argparse.Namespace, service: Service) -> None:
    current = page.port_of(service.home)
    if args.action == "down":
        print("The review page is stopped." if page.stop(service.home, args.port or current) else "The review page was not running.")
        return
    args.port = args.port or current
    if args.action == "serve":
        _serve(service, args.port)
        return
    with service.connect():
        pass  # Says to run `aef up` here, instead of opening a page that cannot show anything.
    # A page that already runs is replaced, so that it never serves older code.
    for port in {current, args.port}:
        page.stop(service.home, port)
    page.start(service.home, args.port)
    address = f"http://localhost:{args.port}"
    print(f"The review page {'is open' if page.visit(address) else 'runs'} at {address}. Stop it with: aef ui down")


def run(args: argparse.Namespace, service: Service) -> int:
    match args.command:
        case "down":
            if page.stop(service.home, page.port_of(service.home)):
                print("The review page is stopped.")
            container.down(service.home)
        case "up" | "init":
            if args.command == "up":
                container.up(service.home)
            service.setup()
            print(f"Ready in {service.home}." + ("" if service.key.exists else " Next: run `aef key` to make your owner key."))
        case "key":
            _new_key(service)
        case "ingest":
            if args.file and not args.host:
                raise ValueError("--file needs --host.")
            done = service.ingest(args.host, args.file)
            print(f"Read {done['sessions']} sessions. {done['new_evidence']} new failures. {done['proposals_filed']} proposals filed or updated.")
        case "reflect":
            _show(service.reflect_on(args.session))
        case "problems":
            found = service.problems()
            if args.json:
                _show(found)
            for p in [] if args.json else [p for p in found if not (p["recurring"] and p["owner"])]:
                print(f"{'RECURS' if p['recurring'] else 'one-off'}  {len(p['tasks']):>3} sessions {p['occurrences']:>4}x  {p['title']}  [{p['signature']}]")
            if not args.json and (mine := view.yours(found)):
                print(f"\nYours to fix\n{view.YOURS}")
                for p in mine:
                    print(f"\n{p['state']}: {p['title']}\n  {p['seen']}\n  What you can do: {p['suggestion']}")
        case "recall":
            if notes := service.recall(args.prompt, args.host):
                print(notes)
        case "search":
            _show(service.search(args.query, args.category))
        case "proposals":
            found = service.proposals()
            if args.json:
                _show(found)
            for p in [] if args.json else found:
                print(f"{p['id']}  {p['status']:<9} {view.kind(p)['label']:<26} {p['title']}")
        case "show":
            _show(service.proposal(args.id))
        case "todo":
            _todo(view.todo(service.todo()), args.id, args.json)
        case "approve" | "reject" | "revoke":
            item = service.proposal(args.id)
            print(json.dumps({k: v for k, v in item.items() if k not in ("proof", "remembered")}, indent=2, ensure_ascii=False))
            about = next((a for a in view.card(item)["actions"] if a["action"] == args.command), None)
            if about:
                print(f"\n{about['head']}\n{about['text']}\n")
            done = service.decide(args.id, args.command, _passphrase(f"Passphrase to {args.command} {args.id}: "), item["content_hash"], args.reason)
            print(f"{args.id} is now {done['status']}.")
            if args.command == "approve" and (after := view.following(item | {"status": "approved"})):
                print("\n".join(["", f"{after['head']}:", *(f"{n}. {step}" for n, step in enumerate(after["steps"], 1)), *(["", "The message for your agent:", after["message"]] if after["message"] else [])]))
            _told(done.get("hosts", []))
        case "config":
            if args.change:
                name, _, value = args.change.partition("=")
                try:
                    number = json.loads(value)
                except ValueError:
                    raise ValueError("Write the change as name=number, such as min_tasks=3.") from None
                _show(service.set_config({name: number}, _passphrase()))
            else:
                _show(service.config())
        case "skill":
            _skill(args, service)
        case "server":
            return _server(args, service)
        case "report":
            data = service.experiments.report()
            if args.json:
                _show(data)
            for part in [] if args.json else view.results(data):
                print(part["head"])
                for text, more in part["items"]:
                    print("\n".join([f"  {text}", *(f"    {row}" for row in more.split("\n") if row)]))
                print()
        case "effect":
            found = service.experiments.effects(args.id)[0]
            if args.json:
                _show(found)
            else:
                print(f"{found['title']}\n{view.effect(found)}")
        case "benchmark":
            if args.action == "list":
                _show(service.experiments.benchmarks())
            else:
                print(f"{service.experiments.propose_benchmark(args.skill, _json(args.tests), args.reason, 'cli')} is waiting for the owner.")
        case "history":
            if args.action == "show":
                _show(service.methods.history() or "No history is signed yet.")
            else:
                print(f"{service.methods.propose_history(args.reason, 'cli')} is waiting for the owner.")
        case "methods":
            _show(service.methods.active())
        case "experiment":
            _experiment(args, service)
        case "verify":
            if broken := service.verify():
                print("\n".join(broken))
                return 1
            print("Everything adds up.")
        case "mcp":
            from aef.mcp.self_evolution.server import build

            build(service, lambda proposal: page.show(service.home, proposal)).run("stdio")
        case "extension":
            print(install.lasting(Path(__file__).parent / "extensions" / "pi"))
        case "slash":
            for host in args.hosts:
                if args.action == "add":
                    print(f"/aef is ready in {host}, from its next session: {slash.add(host)}")
                else:
                    # pi-lens-ignore: python-path-traversal -- the host is one of a fixed list
                    print(f"/aef is {'gone from' if slash.remove(host) else 'not in'} {host}.")
        case "ui":
            _ui(args, service)
        case "tui":
            if not (sys.stdin.isatty() and sys.stdout.isatty()):
                raise ValueError("aef tui needs a terminal. Over SSH, connect with: ssh -t")
            with service.connect():
                pass  # Says to run `aef up` here, before the screen changes.
            from aef.tui import Review

            Review(service, args.proposal).run()
        case "demo":
            from aef.demo import PASSPHRASE, prepare

            signal.signal(signal.SIGTERM, lambda *_: sys.exit(0))  # So that the demo database is removed then too.
            with tempfile.TemporaryDirectory(prefix="aef-demo-") as folder:
                demo, clean = prepare(Path(folder), service.admin_dsn())
                try:
                    print(f"Made-up data. The passphrase is: {PASSPHRASE}", flush=True)
                    _serve(demo, args.port)
                finally:
                    clean()
    return 0


def main() -> None:
    telemetry.setup()
    args = parser().parse_args()
    os.umask(0o077)
    try:
        code = run(args, Service())
    # pi-lens-ignore: unreachable-except -- nothing before it catches these
    except (ValueError, RuntimeError, WrongPassphrase, IntegrityError) as error:
        print(f"aef: {error}", file=sys.stderr)
        code = 1
    except KeyboardInterrupt:
        code = 130
    except OSError as error:
        if error.errno != errno.EADDRINUSE:
            raise
        print(f"aef: port {args.port} is in use. Stop the other program, or choose another with --port.", file=sys.stderr)
        code = 1
    except Exception as error:
        if type(error).__module__.startswith("psycopg"):
            print(f"aef: the database did not answer. Run `aef up`. ({str(error).splitlines()[0]})", file=sys.stderr)
            code = 1
        else:
            raise
    sys.exit(code)
