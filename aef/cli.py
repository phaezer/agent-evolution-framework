"""The command line. Commands that decide something ask for the passphrase on the terminal and take it from nowhere else."""

from __future__ import annotations

import argparse
import errno
import getpass
import json
import os
import signal
import socket
import sys
import tempfile
from pathlib import Path
from typing import Any

from aef import container, page, telemetry
from aef.adapters.registry import ADAPTERS
from aef.core.governance.decisions import IntegrityError
from aef.core.governance.keys import WrongPassphrase
from aef.service import Service


def _passphrase(prompt: str = "Passphrase: ") -> str:
    if not sys.stdin.isatty():
        raise RuntimeError("This needs a person at a terminal.")
    return getpass.getpass(prompt)


def _new_key(service: Service) -> None:
    first = _passphrase("Choose a passphrase (10 or more characters): ")
    if first != _passphrase("Type it again: "):
        raise ValueError("The two did not match.")
    print(f"Owner key made. Fingerprint: {service.create_key(first)['fingerprint']}")


def _show(value: Any) -> None:
    print(json.dumps(value, indent=2, ensure_ascii=False, default=str))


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
    sub.add_parser("verify", help="check that nothing was altered")
    sub.add_parser("mcp", help="run the MCP server on stdio")
    sub.add_parser("extension", help="print where the Pi extension is")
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
            tests = json.loads(args.tests.read_text()) if args.tests else None
            # Anyone with a shell can run this, so the draft never claims to be the owner's.
            made = skills.create(args.file.read_text(), tests or [], args.reason, [], author="cli") if args.action == "create" else skills.modify(args.file.read_text(), args.reason, tests, author="cli")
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
            for p in [] if args.json else found:
                print(f"{'RECURS' if p['recurring'] else 'one-off'}  {len(p['tasks']):>3} sessions {p['occurrences']:>4}x  {p['title']}  [{p['signature']}]")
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
                print(f"{p['id']}  {p['status']:<9} {p['title']}")
        case "show":
            _show(service.proposal(args.id))
        case "approve" | "reject" | "revoke":
            item = service.proposal(args.id)
            print(json.dumps({k: v for k, v in item.items() if k not in ("proof", "remembered")}, indent=2, ensure_ascii=False))
            done = service.decide(args.id, args.command, _passphrase(f"Passphrase to {args.command} {args.id}: "), item["content_hash"], args.reason)
            print(f"{args.id} is now {done['status']}.")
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
        case "verify":
            if broken := service.verify():
                print("\n".join(broken))
                return 1
            print("Everything adds up.")
        case "mcp":
            from aef.mcp.self_evolution.server import build

            build(service, lambda proposal: page.show(service.home, proposal)).run("stdio")
        case "extension":
            print(Path(__file__).parent / "extensions" / "pi")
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
