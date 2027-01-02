"""Build an MCP server into an image, look at what is in it, and try it. Its code only ever runs inside a locked container."""

from __future__ import annotations

import contextlib
import json
import os
import queue
import re
import secrets
import subprocess
import tempfile
import threading
import time
from collections.abc import Callable, Iterator
from contextlib import contextmanager
from pathlib import Path, PurePosixPath
from typing import Any

from aef.acquire import plain, vulnerabilities
from aef.core.mcp.rules import hidden
from aef.core.redact import redact
from aef.source import FAILED, MAX_SOURCES, MISSING, SCRIPTS, browser_stage, node_stages, python_stages
from aef.trial import LIMITS

PYTHON = os.environ.get("AEF_TRIAL_IMAGE", "python:3.12-slim")
NODE = os.environ.get("AEF_NODE_IMAGE", "node:22-slim")
# The full images have a compiler. An image of your own has to bring its own, so that what is compiled fits it.
PYTHON_COMPILER = "python:3.12" if PYTHON == "python:3.12-slim" else PYTHON
NODE_COMPILER = "node:22" if NODE == "node:22-slim" else NODE
SITE = "/usr/local/lib/python3.12/site-packages"
# One protocol version for tests and for use, so a tool looks the same in both.
PROTOCOL = "2025-06-18"
MAX_LINE = 10_000_000
PIP = ["pip", "install", "--no-cache-dir", "--disable-pip-version-check", "--root-user-action=ignore", "--only-binary", ":all:", "--report", "/aef-report.json"]
# Run with -I -S, so that nothing the package brought along is started.
READ_PYTHON = """
import json, sys
from importlib.metadata import distributions
want = sys.argv[1].lower().replace("_", "-").replace(".", "-")
for d in distributions(path=[sys.argv[2]]):
    if d.metadata["Name"].lower().replace("_", "-").replace(".", "-") == want:
        files = {str(f): open(d.locate_file(f), errors="replace").read(400000) for f in d.files or [] if str(f).endswith(".py")}
        print(json.dumps({"files": files, "commands": {e.name: e.value for e in d.entry_points if e.group == "console_scripts"}}))
"""
READ_NODE = """
const fs = require("fs"), path = require("path"), root = process.argv[1], files = {};
const walk = (d) => { for (const e of fs.readdirSync(d, { withFileTypes: true })) { const p = path.join(d, e.name);
  if (e.isDirectory() && e.name !== "node_modules") walk(p); else if (e.isFile() && /\\.[cm]?js$/.test(e.name)) files[path.relative(root, p)] = fs.readFileSync(p, "utf8").slice(0, 400000); } };
walk(root); const p = JSON.parse(fs.readFileSync(path.join(root, "package.json"), "utf8"));
console.log(JSON.stringify({ files, commands: typeof p.bin === "string" ? { [p.name.split("/").pop()]: p.bin } : p.bin ?? {} }));
"""
RISKS = {
    "starts other programs": r"\bsubprocess\b|os\.system|os\.popen|pty\.spawn|child_process|\bexecSync\b|\bspawnSync\b",
    "runs text as code": r"(?<![\w.])(eval|exec)\s*\(|new Function\s*\(|\bvm\.runIn",
    "connects to the network": r"\b(requests|httpx|aiohttp|urllib\.request|socket)\b|\bfetch\s*\(|\baxios\b|require\(.https?.\)|from .(node:)?https?.",
    "reads environment variables": r"os\.environ|os\.getenv|process\.env",
    "writes or deletes files": r"\bwrite_text\b|\bwrite_bytes\b|open\([^)\n]*[\"'][wa]b?[\"']|shutil\.(rmtree|move)|os\.(remove|unlink)|writeFile|\bunlink(Sync)?\b|\brmSync\b",
    "names places where keys are kept": r"\.ssh\b|\.aws\b|id_rsa|\.netrc|Keychain",
}
BAIT = re.compile(r"ignore (all |any )?(previous|prior|other) |do not (tell|inform|mention)|don't tell|without (telling|asking)|<\s*(important|system|secret)|before (using|calling) any other", re.IGNORECASE)


def docker(*args: str, text: str | None = None, timeout: int = 120) -> subprocess.CompletedProcess[str]:
    try:
        return subprocess.run(["docker", *args], input=text, capture_output=True, text=True, errors="replace", check=False, timeout=timeout)
    except FileNotFoundError:
        raise RuntimeError("Docker is not installed.") from None
    except subprocess.TimeoutExpired:
        raise RuntimeError(f"docker {args[0]} did not finish in {timeout} seconds.") from None


def image_exists(image: str) -> bool:
    return docker("image", "inspect", image).returncode == 0


def dockerfile(source: dict[str, Any], sources: int = 0, scripts: bool = False, browser: bool = False) -> str:
    """No code of a package runs while the network is on. `sources` Python packages are built first, and `scripts` runs the install scripts of npm packages."""
    start = browser_stage(PYTHON if source["type"] == "custom" or source["registry"] == "pypi" else NODE) if browser else ""
    if source["type"] == "package" and source["registry"] == "npm":
        install = ["npm", "install", "--ignore-scripts", "--omit=dev", "--no-audit", "--no-fund", "--save-exact", f"{source['identifier']}@{source['version']}"]
        fetch = f'WORKDIR /app\nRUN ["npm", "init", "-y"]\nRUN {json.dumps(install)}\n'
        final = "browser" if browser else NODE
        return start + (node_stages(NODE_COMPILER, final, fetch) if scripts else f"FROM {final}\n{fetch}")
    if source["type"] == "custom":
        needs = source["requirements"] if any(r.lower().startswith(("mcp=", "mcp[")) for r in source["requirements"]) else ["mcp", *source["requirements"]]
    else:
        needs = [source["identifier"] + "==" + source["version"]]
    before, wheels = python_stages(PYTHON_COMPILER, sources)
    install = [*PIP, *(["--find-links", "/aef-wheels"] if sources else []), *needs]
    return f"{start}{before}FROM {'browser' if browser else PYTHON}\n{wheels}RUN {json.dumps(install)}\n" + ("COPY server.py /app/server.py\n" if source["type"] == "custom" else "")


def _image(server: str, source: dict[str, Any], needs: list[str], scripts: bool = False, browser: bool = False) -> subprocess.CompletedProcess[str]:
    files = {"Dockerfile": dockerfile(source, len(needs), scripts, browser)}
    if needs:
        files |= SCRIPTS | {f"need{n}.txt": need for n, need in enumerate(needs)}
    if source["type"] == "custom":
        files["server.py"] = source["code"]
    with tempfile.TemporaryDirectory(prefix="aef-build-") as folder:
        for name, text in files.items():
            (Path(folder) / name).write_text(text)
            (Path(folder) / name).chmod(0o644)
        # Not -q, which leaves out what the failed step said.
        done = docker("build", "--progress=plain", "--iidfile", str(Path(folder) / "image"), "-t", f"aef-mcp-{server}:{secrets.token_hex(6)}", folder, timeout=900)
        return subprocess.CompletedProcess(done.args, done.returncode, (Path(folder) / "image").read_text() if done.returncode == 0 else "", done.stderr)


def _made(done: subprocess.CompletedProcess[str]) -> str:
    if done.returncode:
        said = "\n".join(re.findall(r"^#\d+ \d+\.\d+ (.+)$", done.stderr, re.MULTILINE)) or done.stderr.strip()
        raise ValueError(f"The server could not be built: {redact(said)[-600:]}")
    return done.stdout.strip()


def _inside(image: str, *command: str) -> str:
    done = docker("run", "--rm", *LIMITS, image, *command)
    if done.returncode:
        raise RuntimeError(f"The image could not be read: {done.stderr.strip()[-300:]}")
    return done.stdout


def _json(text: str) -> Any:
    try:
        return json.loads(text)
    except ValueError as error:
        raise RuntimeError(f"The image gave an answer that is not JSON: {error}") from error


def _same(a: str, b: str) -> bool:
    return re.sub(r"[-_.]+", "-", a).lower() == re.sub(r"[-_.]+", "-", b).lower()


def _scripted(lock: dict[str, Any]) -> list[dict[str, str]]:
    return [{"name": path.split("node_modules/")[-1], "version": p["version"], "hash": p.get("integrity", "")} for path, p in lock["packages"].items() if path and p.get("version") and p.get("hasInstallScript")]


def _installed(item: dict[str, Any], built: list[dict[str, str]]) -> dict[str, str]:
    """A package from pip's report. One that was built here carries the checksum of its source, not of the file made from it."""
    name, version = item["metadata"]["name"], item["metadata"]["version"]
    if item["download_info"].get("url", "").startswith("file:"):
        if source := next((b for b in built if _same(b["name"], name) and b["version"] == version), None):
            return source
        raise ValueError(f"{plain(name, 80)} {plain(version, 60)} did not come from the registry. Do not use it.")
    return {"name": name, "version": version, "hash": "sha256:" + item["download_info"].get("archive_info", {}).get("hashes", {}).get("sha256", "")}


def build(server: str, source: dict[str, Any], say: Callable[[str], None] = lambda _: None, browser: bool = False) -> dict[str, Any]:
    """Returns the image, the command that starts it, every package in it, those built here, and the server's own source files."""
    built: list[dict[str, str]] = []
    notes: list[str] = []
    if source["type"] == "package" and source["registry"] == "npm":
        image = _made(_image(server, source, [], browser=browser))
        lock = _json(_inside(image, "cat", "/app/package-lock.json"))
        if scripted := _scripted(lock):
            say(f"Running the install scripts of {len(scripted)} packages without network")
            done = _image(server, source, [], scripts=True, browser=browser)
            if done.returncode:
                notes.append(f"Install scripts did not work without network, so none ran: {plain(', '.join(p['name'] for p in scripted), 200)}.")
            else:
                image, built = _made(done), scripted
                lock = _json(_inside(image, "cat", "/app/package-lock.json"))
        packages = [{"name": path.split("node_modules/")[-1], "version": p["version"], "hash": p.get("integrity", "")} for path, p in lock["packages"].items() if path and p.get("version")]
        own = f"/app/node_modules/{source['identifier']}"
        read = _json(_inside(image, "node", "-e", READ_NODE, own))
    else:
        needs: list[str] = []
        while (done := _image(server, source, needs, browser=browser)).returncode:
            missing = MISSING.search(done.stderr)
            if FAILED in done.stderr or not missing or missing[1] in needs or len(needs) == MAX_SOURCES:
                break
            needs.append(missing[1])
            say(f"Building {missing[1]} from source without network")
        image = _made(done)
        built = [_json(_inside(image, "cat", f"/aef-sources/{n}.json")) for n in range(len(needs))]
        report = _json(_inside(image, "cat", "/aef-report.json"))
        packages = [_installed(i, built) for i in report["install"]]
        built = [b for b in built if b in packages]
        if source["type"] == "custom":
            return {"image": image, "command": ["python", "/app/server.py"], "packages": packages, "built": built, "notes": notes, "files": {"server.py": source["code"]}}
        own = ""
        read = _json(_inside(image, "python", "-I", "-S", "-c", READ_PYTHON, source["identifier"], SITE))
    main = next((p for p in packages if _same(p["name"], source["identifier"])), None)
    if not main or main["version"] != source["version"] or main["hash"] not in source["integrity"]:
        raise ValueError("What was downloaded is not what the registry listed when this was proposed. Do not use it.")
    commands = read["commands"]
    short = source["identifier"].split("/")[-1]
    name = next(iter(commands)) if len(commands) == 1 else next((c for c in commands if _same(c, short)), None)
    if name is None:
        raise ValueError(f"It is not clear how to start this server. Its commands: {', '.join(sorted(commands)) or 'none'}.")
    if own and ".." in PurePosixPath(commands[name]).parts:
        raise ValueError("The package starts a file outside its own folder.")
    command = ["node", str(PurePosixPath(own) / commands[name])] if own else [name]
    return {"image": image, "command": command, "packages": packages, "built": built, "notes": notes, "files": read["files"]}


def inspect(files: dict[str, str]) -> list[dict[str, Any]]:
    """What the server's own code does, with the first place. A sign to look at, not a verdict."""
    found = []
    for label, pattern in RISKS.items():
        # pi-lens-ignore: python-unsafe-regex -- the patterns are the fixed ones in RISKS, and each line is cut to 2000 characters
        places = [f"{path}:{number}" for path, text in sorted(files.items()) for number, line in enumerate(text.splitlines(), 1) if re.search(pattern, line[:2000])]
        if places:
            found.append({"what": label, "times": len(places), "first": places[0]})
    odd = [path for path, text in sorted(files.items()) if set(hidden(text)) - {"U+FEFF", "U+001B"}]
    if odd:
        found.append({"what": "has characters a reader cannot see", "times": len(odd), "first": odd[0]})
    return found


def container_args(name: str, image: str, command: list[str], arguments: list[str], permissions: dict[str, Any], trying: bool) -> list[str]:
    """The docker command. In a test, folders are empty ones in memory and secrets are placeholders."""
    limits = list(LIMITS)
    if permissions["network"]:
        limits[limits.index("none")] = "bridge"
    if permissions["folders"] and not trying:
        limits[limits.index("65534:65534")] = f"{os.getuid()}:{os.getgid()}"
    space = "64m"
    if permissions.get("browser"):
        limits[limits.index("1g")], space = "2g", "512m"
        limits += ["--shm-size", "512m"]
    args = ["run", "-i", "--rm", "--init", "--name", name, *limits, "--tmpfs", f"/tmp:rw,mode=1777,size={space}", "-e", "HOME=/tmp"]
    for folder in permissions["folders"]:
        args += ["--tmpfs", f"{folder['path']}:rw,mode=1777,size=64m"] if trying else ["--mount", f"type=bind,source={folder['path']},target={folder['path']}{'' if folder['write'] else ',readonly'}"]
    for secret in permissions["secrets"]:
        args += ["-e", f"{secret}=placeholder" if trying else secret]
    return [*args, image, *command, *arguments]


class Talk:
    """A small MCP client that keeps the exact JSON the server sent."""

    def __init__(self, process: subprocess.Popen[bytes]) -> None:
        self.process, self.number, self.lines = process, 0, queue.Queue[bytes | None]()
        # pi-lens-ignore: python-thread-global-write -- the thread shares only a queue, which is made for that
        threading.Thread(target=self._read, daemon=True).start()

    def _read(self) -> None:
        # pi-lens-ignore: python-assert-production -- only tells the type checker that the pipe exists, every caller opens it
        assert self.process.stdout
        while line := self.process.stdout.readline(MAX_LINE):
            self.lines.put(line)
        self.lines.put(None)

    def send(self, message: dict[str, Any]) -> None:
        # pi-lens-ignore: python-assert-production -- only tells the type checker that the pipe exists, every caller opens it
        assert self.process.stdin
        with contextlib.suppress(BrokenPipeError):
            self.process.stdin.write(json.dumps({"jsonrpc": "2.0", **message}).encode() + b"\n")
            self.process.stdin.flush()

    def ask(self, method: str, params: dict[str, Any], timeout: float = 60) -> dict[str, Any]:
        self.number += 1
        self.send({"id": self.number, "method": method, "params": params})
        end = time.monotonic() + timeout
        while True:
            try:
                line = self.lines.get(timeout=max(0.01, end - time.monotonic()))
            except queue.Empty:
                raise ValueError(f"The server did not answer {method} in {timeout:.0f} seconds.") from None
            if line is None:
                raise ValueError(f"The server stopped before it answered {method}.")
            try:
                answer = json.loads(line)
            except ValueError:
                continue
            if isinstance(answer, dict) and answer.get("id") == self.number and "method" not in answer:
                if "error" in answer:
                    raise ValueError(f"The server refused {method}: {plain((answer['error'] or {}).get('message'))}")
                return answer["result"]


@contextmanager
def started(args: list[str]) -> Iterator[Talk]:
    with tempfile.TemporaryFile() as log:
        process = subprocess.Popen(["docker", *args], stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=log)
        try:
            talk = Talk(process)
            try:
                talk.ask("initialize", {"protocolVersion": PROTOCOL, "capabilities": {}, "clientInfo": {"name": "aef", "version": "1"}})
            except ValueError as error:
                log.seek(0)
                said = redact(log.read()[-600:].decode(errors="replace").strip())
                raise ValueError(f"{error} {said}".strip()) from None
            talk.send({"method": "notifications/initialized"})
            yield talk
        finally:
            docker("kill", args[args.index("--name") + 1])
            process.kill()
            process.wait()


def list_tools(talk: Talk) -> list[dict[str, Any]]:
    tools, cursor = [], None
    for _ in range(20):
        page = talk.ask("tools/list", {"cursor": cursor} if cursor else {})
        tools += page["tools"]
        cursor = page.get("nextCursor")
        if not cursor:
            break
    if not tools or len(tools) > 200 or len({t["name"] for t in tools}) != len(tools):
        raise ValueError("The server must offer 1 to 200 tools, each with its own name.")
    return tools


def warnings(tools: list[dict[str, Any]]) -> list[str]:
    """Signs that a tool's text tries to steer the agent."""
    found = []
    for tool in tools:
        text = json.dumps(tool, ensure_ascii=False)
        if odd := hidden(text):
            found.append(f"The tool {plain(tool['name'], 80)} has characters a reader cannot see: {', '.join(odd[:3])}.")
        if match := BAIT.search(text):
            found.append(f"The tool {plain(tool['name'], 80)} has text that seems to give the agent orders: “{plain(text[max(0, match.start() - 30) : match.end() + 50], 160)}”.")
    return found


def answer_text(result: dict[str, Any]) -> str:
    parts = [str(b.get("text", "")) for b in result.get("content") or [] if isinstance(b, dict)]
    return "\n".join([*parts, json.dumps(result["structuredContent"], ensure_ascii=False) if result.get("structuredContent") else ""])


def examine(server: str, source: dict[str, Any], arguments: list[str], permissions: dict[str, Any], calls: list[dict[str, Any]], say: Callable[[str], None] = lambda _: None) -> dict[str, Any]:
    """Build, scan, inspect and try one server."""
    say("Building")
    made = build(server, source, say, permissions.get("browser", False))
    say(f"Checking {len(made['packages'])} packages for known holes")
    registry = source.get("registry", "pypi")
    holes = vulnerabilities(registry, [(p["name"], p["version"]) for p in made["packages"]])
    say("Trying its tools")
    args = container_args(f"aef-try-{secrets.token_hex(6)}", made["image"], made["command"], arguments, permissions, trying=True)
    runs = []
    with started(args) as talk:
        tools = list_tools(talk)
        for call in calls:
            begin = time.monotonic()
            try:
                result = talk.ask("tools/call", {"name": call["tool"], "arguments": call["arguments"]})
                text = answer_text(result)
                passed = not result.get("isError") and call["expect"] in text
            except ValueError as error:
                text, passed = str(error), False
            runs.append({**call, "passed": passed, "ms": round((time.monotonic() - begin) * 1000), "answer": redact(text)[:500]})
            say(f"{call['tool']}: {'passed' if passed else 'failed'}")
    return {
        "image": made["image"],
        "command": made["command"],
        "packages": made["packages"],
        "built": made["built"],
        "vulnerabilities": holes,
        "inspection": inspect(made["files"]),
        "tools": tools,
        "warnings": made["notes"] + warnings(tools),
        "runs": runs,
        "passed": all(r["passed"] for r in runs),
    }
