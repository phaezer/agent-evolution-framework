"""The command line. Commands that decide something ask for the passphrase on the terminal and take it from nowhere else."""

from __future__ import annotations

import argparse
import getpass
import json
import os
import signal
import sys
import tempfile
from pathlib import Path
from typing import Any

from aef import container, telemetry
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

    print(f"Open http://127.0.0.1:{port}", flush=True)
    uvicorn.run(build(service, port), host="127.0.0.1", port=port, log_level="warning")


def parser() -> argparse.ArgumentParser:
    main = argparse.ArgumentParser(prog="aef", description="Learn from what your coding agent really did.")
    sub = main.add_subparsers(dest="command", required=True)
    sub.add_parser("up", help="start the database in Docker and set everything up")
    sub.add_parser("down", help="stop the database, the data stays")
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
    sub.add_parser("verify", help="check that nothing was altered")
    sub.add_parser("mcp", help="run the MCP server on stdio")
    sub.add_parser("extension", help="print where the Pi extension is")
    ui = sub.add_parser("ui", help="open the review page")
    ui.add_argument("--port", type=int, default=8377)
    demo = sub.add_parser("demo", help="try it on made-up sessions, apart from your own data")
    demo.add_argument("--port", type=int, default=8378)
    return main


def run(args: argparse.Namespace, service: Service) -> int:
    match args.command:
        case "down":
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
        case "verify":
            if broken := service.verify():
                print("\n".join(broken))
                return 1
            print("Everything adds up.")
        case "mcp":
            from aef.mcp.self_evolution.server import build

            build(service).run("stdio")
        case "extension":
            print(Path(__file__).parent / "extensions" / "pi")
        case "ui":
            _serve(service, args.port)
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
    except Exception as error:
        if type(error).__module__.startswith("psycopg"):
            print(f"aef: the database did not answer. Run `aef up`. ({str(error).splitlines()[0]})", file=sys.stderr)
            code = 1
        else:
            raise
    sys.exit(code)
