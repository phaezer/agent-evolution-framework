"""Find MCP servers in the public registry and judge them by facts anyone can check. Nothing is downloaded to run."""

from __future__ import annotations

import json
import re
import urllib.error
import urllib.parse
import urllib.request
from datetime import UTC, datetime
from typing import Any

from aef.core.mcp.rules import PACKAGE, VERSION, hidden

REGISTRY = "https://registry.modelcontextprotocol.io/v0/servers"
MAX_BYTES = 20_000_000
STALE_DAYS = 365


class Missing(ValueError):
    """The service answered that there is no such thing."""


def fetch(url: str, body: Any = None) -> Any:
    request = urllib.request.Request(url, data=json.dumps(body).encode() if body is not None else None, headers={"accept": "application/json", "content-type": "application/json", "user-agent": "agent-evolution-framework"})
    host = urllib.parse.urlsplit(url).netloc
    try:
        with urllib.request.urlopen(request, timeout=20) as answer:  # noqa: S310 - every address is https and built here # nosemgrep: python.lang.security.audit.dynamic-urllib-use-detected.dynamic-urllib-use-detected
            data = answer.read(MAX_BYTES + 1)
    except urllib.error.HTTPError as error:
        if error.code == 404:
            raise Missing(f"{host} does not know it.") from None
        raise RuntimeError(f"{host} answered with error {error.code}. Try again later.") from None
    except OSError as error:
        raise RuntimeError(f"{host} did not answer: {error}") from None
    if len(data) > MAX_BYTES:
        raise RuntimeError(f"The answer of {host} is too long.")
    try:
        return json.loads(data)
    except ValueError:
        raise RuntimeError(f"{host} sent something that is not JSON.") from None


def plain(value: Any, limit: int = 300) -> str:
    """Text from strangers: one line, no hidden characters, short."""
    text = " ".join(str(value or "").split())
    for code in hidden(text):
        text = text.replace(chr(int(code[2:], 16)), "")
    return text[:limit]


def discover(query: str, limit: int = 10) -> list[dict[str, Any]]:
    """Servers whose name has one of the words. Those that run on this machine come first."""
    words = list(dict.fromkeys(w for w in re.findall(r"[a-z0-9]+", query.lower()) if len(w) > 2))[:4]
    if not words:
        raise ValueError("Search with a word of 3 or more letters.")
    found: dict[str, dict[str, Any]] = {}
    for word in words:
        for entry in fetch(f"{REGISTRY}?{urllib.parse.urlencode({'search': word, 'limit': 100, 'version': 'latest'})}").get("servers") or []:
            server = entry.get("server") or {}
            packages = [
                {"registry": p["registryType"], "identifier": p["identifier"], "version": plain(p.get("version"), 60), "secrets": [plain(v.get("name"), 64) for v in p.get("environmentVariables") or [] if v.get("isSecret")]}
                for p in server.get("packages") or []
                if p.get("registryType") in PACKAGE and (p.get("transport") or {}).get("type") == "stdio" and PACKAGE[p["registryType"]].fullmatch(str(p.get("identifier")))
            ]
            name = plain(server.get("name"), 200)
            text = f"{name} {server.get('title', '')} {server.get('description', '')}".lower()
            found[name] = {
                "name": name,
                "description": plain(server.get("description")),
                "repository": plain((server.get("repository") or {}).get("url"), 200),
                "packages": packages,
                "can_install": bool(packages),
                "matches": sum(w in text for w in words),
            }
    return sorted(found.values(), key=lambda s: (not s["can_install"], -s["matches"], s["name"]))[:limit]


def vulnerabilities(registry: str, packages: list[tuple[str, str]]) -> list[dict[str, str]]:
    """Known holes in exact versions, from the public OSV database."""
    ecosystem = {"pypi": "PyPI", "npm": "npm"}[registry]
    found = []
    for start in range(0, len(packages), 500):
        part = packages[start : start + 500]
        answer = fetch("https://api.osv.dev/v1/querybatch", {"queries": [{"package": {"name": n, "ecosystem": ecosystem}, "version": v} for n, v in part]})
        results = answer.get("results") or []
        if len(results) != len(part):
            raise RuntimeError("The vulnerability database gave an incomplete answer. Try again later.")
        found += [{"package": n, "version": v, "id": plain(x.get("id"), 60)} for (n, v), r in zip(part, results, strict=True) for x in r.get("vulns") or []]
    return found


def _pypi(name: str, version: str | None) -> dict[str, Any]:
    data = fetch(f"https://pypi.org/pypi/{name}/{version}/json" if version else f"https://pypi.org/pypi/{name}/json")
    info, files = data["info"], data.get("urls") or []
    wheels = [f for f in files if f["packagetype"] == "bdist_wheel"]
    links = [str(u) for u in (info.get("project_urls") or {}).values()] + [str(info.get("home_page") or "")]
    licenses = [c.split(" :: ")[-1] for c in info.get("classifiers") or [] if c.startswith("License ::")]
    return {
        "version": info["version"],
        "integrity": sorted(f"sha256:{f['digests']['sha256']}" for f in files),
        "released": min((f["upload_time_iso_8601"] for f in files), default=""),
        "license": plain(info.get("license_expression") or ", ".join(licenses) or str(info.get("license") or "").split("\n")[0], 80),
        "links": links,
        "dependencies": sorted({re.split(r"[ ;<>=!~\[(]", d)[0] for d in info.get("requires_dist") or [] if "extra ==" not in d}),
        "withdrawn": bool(info.get("yanked")),
        "needs_build": not wheels,
    }


def _npm(name: str, version: str | None) -> dict[str, Any]:
    data = fetch(f"https://registry.npmjs.org/{urllib.parse.quote(name, safe='@')}")
    version = version or (data.get("dist-tags") or {}).get("latest")
    one = (data.get("versions") or {}).get(version)
    if not one:
        raise Missing(f"{name} has no version {version}.")
    repository = one.get("repository") or {}
    return {
        "version": version,
        "integrity": [one["dist"]["integrity"]] if one["dist"].get("integrity") else [],
        "released": (data.get("time") or {}).get(version, ""),
        "license": plain(one.get("license") if isinstance(one.get("license"), str) else "", 80),
        "links": [repository if isinstance(repository, str) else str(repository.get("url") or ""), str(one.get("homepage") or "")],
        "dependencies": sorted(one.get("dependencies") or {}),
        "withdrawn": bool(one.get("deprecated")),
        "needs_build": bool(one.get("hasInstallScript")),
    }


def evaluate(registry: str, identifier: str, version: str | None = None) -> dict[str, Any]:
    """Facts and the concerns that fixed rules draw from them. A short list of concerns is not proof of safety."""
    if registry not in PACKAGE or not PACKAGE[registry].fullmatch(identifier) or (version and not VERSION.fullmatch(version)):
        raise ValueError("Name a registry (pypi or npm), a package, and an exact version or none.")
    try:
        facts = (_pypi if registry == "pypi" else _npm)(identifier, version)
    except Missing:
        raise ValueError(f"{registry} has no package {identifier}{f' {version}' if version else ''}.") from None
    links = " ".join(facts.pop("links"))
    match = re.search(r"github\.com[/:]([\w.-]+)/([\w.-]+?)(?:\.git)?(?=[/#?\s]|$)", links)
    repository: dict[str, Any] = {}
    if match:
        address = f"https://github.com/{match[1]}/{match[2]}"
        try:
            data = fetch(f"https://api.github.com/repos/{match[1]}/{match[2]}")
            repository = {"url": address, "stars": data.get("stargazers_count"), "archived": data.get("archived"), "last_change": data.get("pushed_at"), "license": (data.get("license") or {}).get("spdx_id")}
        except Missing:
            repository = {"url": address, "missing": True}
        except RuntimeError as error:
            repository = {"url": address, "unknown": str(error)}
    holes = vulnerabilities(registry, [(identifier, facts["version"])])
    age = (datetime.now(UTC) - datetime.fromisoformat(facts["released"])).days if facts["released"] else None
    concerns = []
    if holes:
        concerns.append(f"{len(holes)} known security holes in this version")
    if facts["withdrawn"]:
        concerns.append("its makers withdrew or deprecated this version")
    if repository.get("archived"):
        concerns.append("its repository is archived, so nobody fixes it")
    avoid = bool(concerns)
    if age is None or age > STALE_DAYS:
        concerns.append("no release in the last 12 months" if age else "release date unknown")
    if not facts["license"] and repository.get("license") in (None, "NOASSERTION"):
        concerns.append("no clear license")
    if not repository or repository.get("missing"):
        concerns.append("no public source repository was found")
    elif "unknown" in repository:
        concerns.append("the repository could not be checked")
    elif (repository.get("stars") or 0) < 50:
        concerns.append("few people follow the repository")
    if facts["needs_build"]:
        concerns.append("it runs code while it installs. That code gets no network here, so it may not work")
    return {
        "source": {"type": "package", "registry": registry, "identifier": identifier, "version": facts["version"], "integrity": facts["integrity"]},
        "released": facts["released"][:10],
        "license": facts["license"] or repository.get("license") or "",
        "repository": repository,
        "dependencies": facts["dependencies"][:60],
        "vulnerabilities": holes,
        "concerns": concerns,
        "advice": "avoid" if avoid else "look closely" if concerns else "no concerns found",
        "checked": datetime.now(UTC).date().isoformat(),
    }
