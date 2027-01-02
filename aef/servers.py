"""The life of an MCP server: found, allowed to download, built and tested, signed for use, watched, and removed."""

from __future__ import annotations

import fcntl
import json
import os
import secrets
import signal
import subprocess
import sys
import time
from collections.abc import Callable, Iterator
from contextlib import contextmanager
from pathlib import Path
from typing import TYPE_CHECKING, Any, BinaryIO, cast

from psycopg.types.json import Jsonb

from aef import acquire, install, workshop
from aef.adapters.registry import ADAPTERS, adapter
from aef.core.mcp.rules import HOSTS, active_servers, check_calls, check_name, check_permissions, check_source, harmless, hidden, next_version
from aef.core.redact import redact
from aef.relay import Relay, serve
from aef.schemas import MAX_REASON, digest
from aef.telemetry import traced

if TYPE_CHECKING:
    from aef.service import Service

Trust = dict[str, dict[str, Any]]
NOTHING: dict[str, Any] = {"network": False, "folders": [], "secrets": []}
PRIVATE = (".ssh", ".aws", ".gnupg", ".kube", ".docker", ".config", ".claude", ".claude.json", ".pi", ".agents", ".codex", "Library")


def forbidden(home: Path) -> tuple[Path, ...]:
    """Places with keys, settings or the record itself. Neither they nor a folder around them can be shared."""
    return (home.resolve(), *((Path.home() / name).resolve() for name in PRIVATE), Path("/etc").resolve(), Path("/var/run").resolve(), Path("/usr"), Path("/bin"), Path("/app"), Path("/proc"), Path("/sys"), Path("/dev"))


def _reason(text: str, what: str = "reason") -> str:
    text = redact(" ".join(text.split()))
    if not 10 <= len(text) <= MAX_REASON:
        raise ValueError(f"The {what} must have 10 to {MAX_REASON} characters. It has {len(text)}.")
    return text


def _arguments(arguments: list[str]) -> list[str]:
    if len(arguments) > 20 or any(not isinstance(a, str) or not 0 < len(a) <= 300 or hidden(a) or redact(a) != a for a in arguments):
        raise ValueError("At most 20 start arguments of 1 to 300 characters, without secrets.")
    return arguments


def _permissions(asked: dict[str, Any] | None) -> dict[str, Any]:
    """A browser is named only when it is wanted, so that earlier signatures stay as they are."""
    return {key: value for key, value in (asked or NOTHING).items() if key != "browser" or value}


def _stored(file: Path) -> Any:
    """One of AEF's own JSON files. The reason names the file, never what is in it."""
    try:
        return json.loads(file.read_text())
    except (OSError, ValueError) as error:
        raise ValueError(f"{file} could not be read: {error}") from error


class Servers:
    def __init__(self, service: Service) -> None:
        self.service = service
        self.drafts = service.home / "mcp-drafts"
        self.secrets = service.home / "mcp-secrets.json"

    # pi-lens-ignore: jscpd:duplicate -- short, and each says what it means for its own kind
    def _trust(self) -> Trust:
        with self.service.connect() as conn:
            return self.service.trust(conn)

    def _active(self, name: str, trust: Trust | None = None) -> dict[str, Any]:
        found = active_servers(self._trust() if trust is None else trust).get(name)
        if not found:
            raise ValueError(f"No approved server is named {name}.")
        return found

    # Finding

    @traced
    def discover(self, query: str) -> list[dict[str, Any]]:
        found = acquire.discover(query)
        with self.service.connect() as conn:
            self.service._audit(conn, "agent", "servers searched", {"query": redact(acquire.plain(query, 100)), "found": len(found)})
        return found

    @traced
    def evaluate(self, registry: str, identifier: str, version: str | None = None) -> dict[str, Any]:
        return acquire.evaluate(registry, identifier, version)

    # First signature: may this package be downloaded and tried?

    @traced
    def propose_install(
        self,
        name: str,
        registry: str,
        identifier: str,
        calls: list[dict[str, Any]],
        reason: str,
        alternatives: str,
        version: str | None = None,
        permissions: dict[str, Any] | None = None,
        arguments: list[str] | None = None,
        evidence: list[str] | None = None,
        author: str = "agent",
    ) -> str:
        check_name(name)
        if self._own_draft(name):
            raise ValueError(f"{name} is already the name of a server made here. Choose another.")
        facts = self.evaluate(registry, identifier, version)
        source = facts.pop("source")
        with self.service.connect() as conn:
            trust = self.service.trust(conn)
            rows = self.service._cited(conn, evidence) if evidence else []
            # The number lets a package be proposed again after a no, as a new question.
            number = sum(t["content"]["kind"] == "mcp-install" and t["content"]["source"] == source and t["content"]["server"] == name for t in trust.values()) + 1
            return self.service._file(
                conn,
                {
                    "kind": "mcp-install",
                    "subject": f"mcp-install:{name}:{registry}:{identifier}:{source['version']}:{number}",
                    "title": f"Download and try the server {name}",
                    "server": name,
                    "source": source,
                    "evaluation": facts,
                    "permissions": _permissions(permissions),
                    "arguments": _arguments(arguments or []),
                    "calls": calls,
                    "reason": _reason(reason),
                    "alternatives": _reason(alternatives, "text about alternatives"),
                    "evidence": sorted({e.id for e in rows}),
                    "approval_level": 3,
                    "author": author,
                },
                author,
            )[0]

    # A server of our own. It stays a draft in the workshop.

    def _own_draft(self, name: str) -> dict[str, Any] | None:
        file = self.drafts / f"{check_name(name)}.json"
        return _stored(file) if file.exists() else None

    @traced
    def create(self, name: str, code: str, calls: list[dict[str, Any]], why_not_existing: str, requirements: list[str] | None = None, permissions: dict[str, Any] | None = None, arguments: list[str] | None = None) -> dict[str, Any]:
        """Keep a draft. Nothing runs until it is tested, and then only in a container."""
        source = {"type": "custom", "code": code, "requirements": requirements or []}
        check_name(name)
        check_source(source)
        check_calls(calls)
        check_permissions(_permissions(permissions), forbidden(self.service.home))
        why = _reason(why_not_existing, "text in why_not_existing")
        with self.service.connect() as conn:
            if not conn.execute("SELECT 1 FROM audit WHERE record->>'action' = 'servers searched' LIMIT 1").fetchone():
                raise ValueError("Look for an existing server with discover_mcp first.")
        if any(p["kind"] == "mcp-install" and p["server"] == name and p["status"] in ("proposed", "approved") for p in self.service.proposals()):
            raise ValueError(f"{name} is already the name of a server from outside. Choose another.")
        self.drafts.mkdir(mode=0o700, exist_ok=True)
        draft = {"server": name, "source": source, "permissions": _permissions(permissions), "arguments": _arguments(arguments or []), "calls": calls, "install": None, "alternatives": why}
        (self.drafts / f"{name}.json").write_text(json.dumps(draft, indent=2))
        return {"server": name, "status": "draft", "next": f'test_mcp_server({{"name": "{name}"}})'}

    def draft(self, name: str) -> dict[str, Any]:
        """What a test would try: our own draft, or the package the owner allowed last."""
        if own := self._own_draft(name):
            return own
        allowed = [(t["at"], pid, t["content"]) for pid, t in self._trust().items() if t["status"] == "approved" and t["content"]["kind"] == "mcp-install" and t["content"]["server"] == name]
        if not allowed:
            raise ValueError(f"There is nothing to test under the name {name}. Write one with create_mcp_server, or wait until the owner allows the download.")
        _, pid, content = max(allowed, key=lambda a: a[0])
        draft = {key: content[key] for key in ("server", "source", "permissions", "arguments", "calls", "alternatives")} | {"install": pid}
        corrected = self._corrected(pid)
        if harmless(content["permissions"]) and corrected.exists():
            draft["calls"] = _stored(corrected)
            check_calls(draft["calls"])
        return draft

    def _corrected(self, install: str) -> Path:
        """Test calls changed after the first signature. Kept beside what was signed, never in its place."""
        return self.drafts / f"{install}.calls.json"

    @traced
    def correct_calls(self, name: str, calls: list[dict[str, Any]]) -> None:
        """New test calls without asking the owner, who sees them before the server can be used."""
        check_calls(calls)
        draft = self.draft(name)
        if calls == draft["calls"]:
            return
        if draft["install"] is None:
            (self.drafts / f"{name}.json").write_text(json.dumps(draft | {"calls": calls}, indent=2))
        elif harmless(draft["permissions"]):
            self.drafts.mkdir(mode=0o700, exist_ok=True)
            self._corrected(draft["install"]).write_text(json.dumps(calls, indent=2))
        else:
            raise ValueError("This server has network, folders or secrets, so the owner has to approve other test calls. File propose_mcp_installation again with them.")
        with self.service.connect() as conn:
            self.service._audit(conn, "agent", "test calls corrected", {"server": name})

    # Testing

    @contextmanager
    def _lock(self) -> Iterator[None]:
        # pi-lens-ignore: unchecked-throwing-call-python, python-path-traversal -- a fixed name in AEF's own folder. If that cannot be written, nothing works and the error must show
        with open(self.service.home / ".mcp.lock", "w") as lock:
            try:
                fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
            except BlockingIOError:
                raise ValueError("Another server is being tested. Wait for it to end.") from None
            yield

    @traced
    def test(self, name: str, say: Callable[[str], None] = lambda _: None) -> dict[str, Any]:
        draft = self.draft(name)
        trying = draft
        if draft["install"] is None and draft["permissions"]["network"]:
            say("The test runs without network, because nobody has allowed it yet")
            trying = draft | {"permissions": draft["permissions"] | {"network": False}}
        with self._lock():
            result = workshop.examine(name, trying["source"], trying["arguments"], trying["permissions"], trying["calls"], say)
        record = {"server": name, "draft": digest(draft), "tested_with_network": trying["permissions"]["network"], **result}
        build = "B-" + digest(record)[:16]
        with self.service.connect() as conn:
            conn.execute("INSERT INTO mcp_builds (id, server, draft, record) VALUES (%s, %s, %s, %s) ON CONFLICT DO NOTHING", [build, name, record["draft"], Jsonb(record)])
            self.service._audit(conn, "rules", "server tested", {"server": name, "build": build, "passed": record["passed"]})
        return {"id": build, **record}

    def last_build(self, draft: dict[str, Any]) -> dict[str, Any] | None:
        with self.service.connect() as conn:
            row = conn.execute("SELECT id, record FROM mcp_builds WHERE draft = %s ORDER BY seq DESC LIMIT 1", [digest(draft)]).fetchone()
        if row and row["id"] != "B-" + digest(row["record"])[:16]:
            raise ValueError("The stored test result was altered. Test the server again.")
        return {"id": row["id"], **row["record"]} if row else None

    def _test_state(self, draft: dict[str, Any]) -> dict[str, Any] | None:
        """Running, finished, failed, or None when this exact draft was not tested."""
        try:
            with self._lock():
                pass
        except ValueError:
            return {"status": "running", "log": self._log(), "next": "Call this again. It waits for the result."}
        if done := self.last_build(draft):
            again = "It cannot be registered yet. If the calls were wrong, call test_mcp_server again with calls that fit the tools and answers shown here. No approval is needed for that."
            if draft["install"] is None:
                again += " If the code is wrong, correct it with create_mcp_server."
            elif not harmless(draft["permissions"]):
                again = "It cannot be registered yet, and testing again gives the same result. If the calls were wrong, file propose_mcp_installation again with calls that fit the tools and answers shown here. The owner has to approve that, because this server has permissions."
            after = f'propose_mcp_registration({{"name": "{draft["server"]}", "hosts": [...], "reason": "..."}})' if done["passed"] else again
            return {
                "status": "finished",
                **{key: done[key] for key in ("id", "passed", "runs", "vulnerabilities", "inspection", "warnings")},
                "tools": [{"name": t["name"], "takes": t.get("inputSchema", {}).get("properties", {})} for t in done["tools"]],
                "next": after,
            }
        failed = self.service.home / "mcp-test.json"
        last = _stored(failed) if failed.exists() else {}
        if last.get("draft") == digest(draft) and last.get("error"):
            failed.unlink()
            return {"status": "failed", "error": last["error"], "next": "Fix it, or call this again to retry."}
        return None

    @traced
    def start_test(self, name: str, wait: float = 0) -> dict[str, Any]:
        """Test in the background and wait up to `wait` seconds, or return the last result for this exact draft."""
        draft = self.draft(name)
        until = time.monotonic() + wait
        while (state := self._test_state(draft)) and state["status"] == "running" and time.monotonic() < until:
            # pi-lens-ignore: python-sleep-in-test -- not a test, it waits for another process that runs one
            time.sleep(0.5)
        if state:
            return state
        # pi-lens-ignore: unchecked-throwing-call-python, python-path-traversal -- a fixed name in AEF's own folder. If that cannot be written, nothing works and the error must show
        with open(self.service.home / "mcp-test.log", "w") as log:
            test = subprocess.Popen([sys.executable, "-m", "aef", "server", "test", name], stdin=subprocess.DEVNULL, stdout=log, stderr=log, start_new_session=True, env={**os.environ, "AEF_HOME": str(self.service.home)})
        try:
            # Waits on the process, not on the lock: looking at the lock could take it from the test as it starts.
            test.wait(max(0.0, until - time.monotonic()))
        except subprocess.TimeoutExpired:
            return {"status": "running", "next": "Call this again. It waits for the result."}
        return self._test_state(draft) or {"status": "failed", "error": self._log(), "next": "Call this again to retry."}

    def note_failure(self, name: str, error: str) -> None:
        (self.service.home / "mcp-test.json").write_text(json.dumps({"draft": digest(self.draft(name)), "error": redact(error)[:1000]}))

    def _log(self) -> str:
        file = self.service.home / "mcp-test.log"
        return file.read_text()[-500:] if file.exists() else ""

    # Second signature: may exactly this image run, with these permissions, in these hosts?

    def _file(self, trust: Trust, conn: Any, name: str, action: str, title: str, reason: str, author: str, rest: dict[str, Any]) -> str:
        current = active_servers(trust).get(name)
        version = next_version(name, trust)
        content = {
            "kind": "mcp",
            "action": action,
            "subject": f"mcp:{name}:{version}",
            "title": title,
            "server": name,
            "server_version": version,
            "base": current["proposal"] if current else None,
            "reason": _reason(reason),
            "approval_level": 3,
            "author": author,
            **rest,
        }
        return self.service._file(conn, content, author)[0]

    @traced
    def propose_registration(self, name: str, reason: str, hosts: list[str], evidence: list[str] | None = None, author: str = "agent") -> str:
        draft = self.draft(name)
        build = self.last_build(draft)
        if not build:
            raise ValueError("Test the server first.")
        if not build["passed"]:
            raise ValueError("The last test of this server failed. Fix it and test it again.")
        with self.service.connect() as conn:
            rows = self.service._cited(conn, evidence) if evidence else []
            trust = self.service.trust(conn)
            current = active_servers(trust).get(name)
            first = trust[draft["install"]]["content"]["calls"] if draft["install"] else draft["calls"]
            return self._file(
                trust, conn, name, "register", f"{'Update' if current else 'Use'} the server {name}", reason, author,
                {key: draft[key] for key in ("source", "permissions", "arguments", "install", "alternatives")}
                | {key: build[key] for key in ("image", "command", "tools", "packages", "vulnerabilities", "inspection", "warnings", "runs", "tested_with_network")}
                | {"build": build["id"], "built": build.get("built", []), "hosts": sorted(set(hosts)), "evidence": sorted({e.id for e in rows})}
                | ({"first_calls": first} if first != draft["calls"] else {}),
            )  # fmt: skip

    @traced
    def rollback(self, name: str, version: int, reason: str, author: str = "agent") -> str:
        with self.service.connect() as conn:
            trust = self.service.trust(conn)
            current = self._active(name, trust)
            old = next(
                (t["content"] for t in trust.values() if t["status"] == "approved" and t["content"]["kind"] == "mcp" and t["content"]["server"] == name and t["content"]["server_version"] == version and t["content"]["action"] != "remove"),
                None,
            )
            if old is None or version >= current["server_version"]:
                raise ValueError(f"{name} has no earlier approved version {version}.")
            keep = ("source", "permissions", "arguments", "install", "alternatives", "image", "command", "tools", "packages", "vulnerabilities", "inspection", "warnings", "runs", "tested_with_network", "build", "hosts", "evidence")
            return self._file(trust, conn, name, "rollback", f"Go back to version {version} of the server {name}", reason, author, {key: old[key] for key in (*keep, "built", "first_calls") if key in old})

    @traced
    def remove(self, name: str, reason: str, author: str = "agent") -> str:
        with self.service.connect() as conn:
            trust = self.service.trust(conn)
            current = self._active(name, trust)
            return self._file(trust, conn, name, "remove", f"Remove the server {name}", reason, author, {"install": current["install"], "hosts": current["hosts"], "evidence": []})

    # In use

    @traced
    def list(self) -> list[dict[str, Any]]:
        trust = self._trust()
        return [
            {
                "name": n,
                "version": s["server_version"],
                "hosts": s["hosts"],
                "permissions": s["permissions"],
                "tools": [t["name"] for t in s["tools"]],
                "proposal": s["proposal"],
                "missing_secrets": sorted(set(s["permissions"]["secrets"]) - set(self._secrets())),
                "performance": self.performance(n, trust),
            }
            for n, s in active_servers(trust).items()
        ]

    def names(self, host: str) -> dict[str, int]:
        return {name: s["server_version"] for name, s in active_servers(self._trust()).items() if host in s["hosts"]}

    def performance(self, name: str, trust: Trust | None = None) -> dict[str, Any]:
        current = self._active(name, trust)
        with self.service.connect() as conn:
            row = conn.execute(
                "SELECT count(*) AS calls, count(*) FILTER (WHERE failed) AS failed, percentile_disc(0.5) WITHIN GROUP (ORDER BY ms) AS median_ms, max(created_at)::text AS last_used FROM mcp_calls WHERE proposal = %s", [current["proposal"]]
            ).fetchone()
        return dict(row or {})

    def _secrets(self) -> dict[str, str]:
        return _stored(self.secrets) if self.secrets.exists() else {}

    def set_secret(self, name: str, value: str) -> None:
        check_permissions(NOTHING | {"secrets": [name]})
        if not value:
            raise ValueError("The secret is empty.")
        fresh = self.secrets.with_suffix(f".{secrets.token_hex(4)}")
        # pi-lens-ignore: python-path-traversal -- a random name beside AEF's own secrets file
        with os.fdopen(os.open(fresh, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600), "w") as file:
            json.dump(self._secrets() | {name: value}, file)
        fresh.replace(self.secrets)

    def run(self, name: str) -> int:
        """Start an approved server for a host on stdio. This is the only way in, and it reads nothing but what was signed."""
        item = self._active(name)
        check_permissions(item["permissions"], forbidden(self.service.home))
        for folder in item["permissions"]["folders"]:
            if not Path(folder["path"]).is_dir():
                raise ValueError(f"The folder {folder['path']} does not exist.")
        known = self._secrets()
        if missing := [s for s in item["permissions"]["secrets"] if s not in known]:
            raise ValueError(f"Store the secret first: aef server secret {missing[0]}")
        if not workshop.image_exists(item["image"]):
            raise ValueError(f"The signed image of {name} is gone from Docker. Test it again and register the new one.")
        container = f"aef-run-{name}-{secrets.token_hex(4)}"
        args = workshop.container_args(container, item["image"], item["command"], item["arguments"], item["permissions"], trying=False)
        env = {**os.environ, **{s: known[s] for s in item["permissions"]["secrets"]}}
        process = subprocess.Popen(["docker", *args], stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=subprocess.DEVNULL, env=env)

        def allowed() -> bool:
            try:
                return self._active(name)["proposal"] == item["proposal"]
            except Exception:  # No proof of approval means no.
                return False

        def record(tool: str, failed: bool, ms: int) -> None:
            try:
                with self.service.connect() as conn:
                    conn.execute("INSERT INTO mcp_calls (server, proposal, tool, failed, ms) VALUES (%s, %s, %s, %s, %s)", [name, item["proposal"], tool, failed, ms])
            except Exception as error:  # A count that is lost must not break the call.
                print(f"aef: a call was not counted: {type(error).__name__}", file=sys.stderr)

        signal.signal(signal.SIGTERM, lambda *_: sys.exit(0))
        try:
            relay = Relay(item["tools"], allowed, record, sys.stdout.buffer, cast(BinaryIO, process.stdin), lambda text: print(f"aef: {text}", file=sys.stderr))
            return serve(process, relay, sys.stdin.buffer)
        finally:
            workshop.docker("kill", container)
            process.kill()

    # Hosts

    def sync(self) -> list[str]:
        """Make each host list exactly the approved servers. Returns what could not be done."""
        problems = []
        for host in HOSTS:
            if host not in ADAPTERS:
                continue
            try:
                wanted = {f"aef-{name}": name for name in self.names(host)}
                there = adapter(host).registered_servers(self.service.home)
                for entry in there - set(wanted):
                    adapter(host).remove_server(entry)
                for entry in set(wanted) - there:
                    adapter(host).add_server(entry, [install.python(), "-m", "aef", "server", "run", wanted[entry]], {"AEF_HOME": str(self.service.home)})
            except (OSError, RuntimeError, ValueError, subprocess.SubprocessError) as error:
                problems.append(f"{host}: {error}")
        return problems
