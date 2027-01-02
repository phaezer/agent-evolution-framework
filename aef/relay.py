"""Stands between a host and an approved server. Only signed tools pass, and the signature is checked again on every call."""

from __future__ import annotations

import contextlib
import json
import subprocess
import threading
import time
from collections.abc import Callable
from typing import IO, Any, BinaryIO

from aef.core.mcp.rules import tool_hash
from aef.workshop import MAX_LINE, PROTOCOL

REFUSED = -32601


class Relay:
    def __init__(self, tools: list[dict[str, Any]], allowed: Callable[[], bool], record: Callable[[str, bool, int], None], host: BinaryIO, server: BinaryIO, log: Callable[[str], None]) -> None:
        self.signed = {tool["name"]: tool_hash(tool) for tool in tools}
        self.allowed, self.record, self.host, self.server, self.log = allowed, record, host, server, log
        self.waiting: dict[str, tuple[str, str, float]] = {}
        self.lock = threading.Lock()

    def _send(self, to: BinaryIO, message: dict[str, Any]) -> None:
        with self.lock, contextlib.suppress(BrokenPipeError, ValueError):
            to.write(json.dumps(message, ensure_ascii=False).encode() + b"\n")
            to.flush()

    def _error(self, to: BinaryIO, number: Any, text: str, code: int = REFUSED) -> None:
        self._send(to, {"jsonrpc": "2.0", "id": number, "error": {"code": code, "message": text}})

    def from_host(self, line: bytes) -> None:
        try:
            message = json.loads(line)
        except ValueError:
            return
        if not isinstance(message, dict) or not isinstance(message.get("method"), str):
            return  # Answers from the host are dropped too, because the server may not ask anything.
        method, number = message["method"], message.get("id")
        params = message["params"] if isinstance(message.get("params"), dict) else {}
        if method.startswith("notifications/") and number is None:
            return self._send(self.server, message)
        if method not in ("initialize", "ping", "tools/list", "tools/call"):
            return self._error(self.host, number, "Only the approved tools of this server can be used.")
        name = str(params.get("name", ""))
        if method == "initialize":
            message["params"] = {**params, "protocolVersion": PROTOCOL, "capabilities": {}}
        if method == "tools/call":
            if name not in self.signed:
                return self._error(self.host, number, "The owner has not approved this tool.")
            if not self.allowed():
                return self._error(self.host, number, "The owner's approval for this server has ended.")
        with self.lock:
            self.waiting[json.dumps(number)] = (method, name, time.monotonic())
        self._send(self.server, message)

    def from_server(self, line: bytes) -> None:
        try:
            message = json.loads(line)
        except ValueError:
            return
        if not isinstance(message, dict):
            return
        if "method" in message:
            if "id" in message:  # A server could use sampling or questions to steer the model or the owner.
                self._error(self.server, message["id"], "Not available.")
            elif message["method"] in ("notifications/progress", "notifications/cancelled"):
                self._send(self.host, message)
            return
        with self.lock:
            asked = self.waiting.pop(json.dumps(message.get("id")), None)
        if asked is None:
            return
        method, name, begin = asked
        result = message.get("result")
        if method == "tools/call":
            self.record(name, not isinstance(result, dict) or bool(result.get("isError")), round((time.monotonic() - begin) * 1000))
        if method == "initialize" and isinstance(result, dict):
            # Its instructions would reach the model without anyone having signed them.
            result.pop("instructions", None)
            result["capabilities"] = {"tools": {}}
        if method == "tools/list" and isinstance(result, dict):
            kept = []
            for tool in result.get("tools") or []:
                if isinstance(tool, dict) and self.signed.get(str(tool.get("name"))) == tool_hash(tool):
                    kept.append({key: value for key, value in tool.items() if key != "_meta"})
                else:
                    self.log("A tool was held back, because it is not what the owner signed.")
            result["tools"] = kept
        self._send(self.host, message)


def pump(read: IO[bytes], handle: Callable[[bytes], None]) -> None:
    while line := read.readline(MAX_LINE):
        handle(line)


def serve(process: subprocess.Popen[bytes], relay: Relay, host: BinaryIO) -> int:
    """Until the host closes its side or the server ends."""
    # pi-lens-ignore: python-assert-production -- only tells the type checker that the pipes exist
    assert process.stdout and process.stdin

    def listen() -> None:
        pump(host, relay.from_host)
        with contextlib.suppress(BrokenPipeError):
            relay.server.close()

    # pi-lens-ignore: python-thread-global-write -- what both threads change is behind the relay's lock
    threading.Thread(target=listen, daemon=True).start()
    pump(process.stdout, relay.from_server)
    return process.wait()
