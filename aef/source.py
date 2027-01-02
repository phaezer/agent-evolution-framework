"""Build packages that come without ready-made files. Code of a package runs only with the network off and never as root, and the compiler stays out of the final image."""

from __future__ import annotations

import json
import re
from datetime import UTC, datetime

MAX_SOURCES = 8
# What pip says when a package has no ready-made file. The text comes from strangers, so only a plain requirement is taken.
MISSING = re.compile(r"No matching distribution found for ([A-Za-z0-9][A-Za-z0-9._-]*(?:\[[A-Za-z0-9._, -]+\])?(?:[<>=!~]{1,3}[A-Za-z0-9.*+!_-]+,?)*)")
FAILED = "AEF could not build from source"
NOBODY = "65534:65534"
# Chromium's own sandbox cannot start without rights that the container does not give. Servers look for a browser in these places.
BROWSER = """RUN : {week} && apt-get update && apt-get install -y --no-install-recommends chromium fonts-liberation && rm -rf /var/lib/apt/lists/*
RUN echo 'export CHROMIUM_FLAGS="$CHROMIUM_FLAGS --no-sandbox"' > /etc/chromium.d/aef && mkdir -p /opt/google/chrome && ln -s /usr/bin/chromium /opt/google/chrome/chrome
ENV CHROME_PATH=/usr/bin/chromium PUPPETEER_EXECUTABLE_PATH=/usr/bin/chromium PLAYWRIGHT_MCP_EXECUTABLE_PATH=/usr/bin/chromium PLAYWRIGHT_MCP_HEADLESS=true
"""

# Network on: downloads and reads, and runs nothing of the package.
FETCH = f"""
import hashlib, io, json, pathlib, subprocess, sys, tarfile, tomllib, urllib.request, zipfile
from pip._vendor.packaging.requirements import Requirement
from pip._vendor.packaging.specifiers import SpecifierSet
from pip._vendor.packaging.version import InvalidVersion, Version
def stop(why): sys.exit("{FAILED}: " + why)
def get(url):
    with urllib.request.urlopen(url, timeout=60) as answer: return answer.read()
want = Requirement(pathlib.Path(sys.argv[1]).read_text())
fits = []
for version, files in json.loads(get(f"https://pypi.org/pypi/{{want.name}}/json"))["releases"].items():
    try: number = Version(version)
    except InvalidVersion: continue
    for f in files:
        if f["packagetype"] == "sdist" and f["filename"].endswith((".tar.gz", ".zip")) and not f["yanked"] and want.specifier.contains(number) and SpecifierSet(f["requires_python"] or "").contains("%d.%d.%d" % sys.version_info[:3]):
            fits.append((number, version, f))
if not fits: stop(f"{{want}} has no ready-made file and no source that fits")
_, version, chosen = max(fits, key=lambda x: x[0])
data = get(chosen["url"])
if hashlib.sha256(data).hexdigest() != chosen["digests"]["sha256"]: stop(f"the source of {{want.name}} does not match its checksum")
project = b""
if chosen["filename"].endswith(".zip"):
    with zipfile.ZipFile(io.BytesIO(data)) as z:
        project = next((z.read(n) for n in z.namelist() if n.count("/") == 1 and n.endswith("/pyproject.toml")), b"")
else:
    with tarfile.open(fileobj=io.BytesIO(data)) as t:
        project = next((t.extractfile(m).read() for m in t if m.isfile() and m.name.removeprefix("./").count("/") == 1 and m.name.endswith("/pyproject.toml")), b"")
tools = [Requirement(r) for r in tomllib.loads(project.decode()).get("build-system", {{}}).get("requires", [])]
if any(t.url for t in tools): stop(f"{{want.name}} wants a build tool from outside PyPI")
pathlib.Path("/source").mkdir()
suffix = ".zip" if chosen["filename"].endswith(".zip") else ".tar.gz"
pathlib.Path("/source/package" + suffix).write_bytes(data)
pathlib.Path("/source.json").write_text(json.dumps({{"name": want.name, "version": version, "hash": "sha256:" + chosen["digests"]["sha256"]}}))
done = subprocess.run([sys.executable, "-m", "pip", "download", "-q", "--disable-pip-version-check", "--no-cache-dir", "--only-binary", ":all:", "-d", "/tools", "setuptools", "wheel", *map(str, tools)], capture_output=True, text=True)
if done.returncode: stop(f"a build tool of {{want.name}} has no ready-made file. " + done.stderr[-300:].replace("No matching", "no matching"))
"""

# Network off, without rights: the only place where code of the package runs.
MAKE = f"""
import glob, subprocess, sys
done = subprocess.run([sys.executable, "-m", "pip", "wheel", "--disable-pip-version-check", "--no-cache-dir", "--no-index", "--find-links", "/tools", "--no-deps", "-w", "/made", *glob.glob("/source/*")], stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True, errors="replace")
if done.returncode: sys.exit(done.stdout[-1500:] + "\\n{FAILED}: it needs something that is not there while the network is off")
"""

# The result is as untrusted as the code that made it. An address among its needs would make pip fetch and run code with the network on.
CHECK = f"""
import email, json, pathlib, sys, zipfile
from pip._vendor.packaging.requirements import Requirement
from pip._vendor.packaging.utils import canonicalize_name, parse_wheel_filename
from pip._vendor.packaging.version import Version
def stop(why): sys.exit("{FAILED}: " + why)
told = json.loads(pathlib.Path("/source.json").read_text())
made = list(pathlib.Path("/made").iterdir())
if len(made) != 1 or made[0].is_symlink() or made[0].suffix != ".whl": stop("it did not give exactly one file")
name, version, *_ = parse_wheel_filename(made[0].name)
with zipfile.ZipFile(made[0]) as z:
    notes = [n for n in z.namelist() if n.count("/") == 1 and n.endswith(".dist-info/METADATA")]
    if len(notes) != 1: stop("its description is missing or doubled")
    about = email.message_from_bytes(z.read(notes[0]))
if {{name, canonicalize_name(about["Name"])}} != {{canonicalize_name(told["name"])}} or {{version, Version(about["Version"])}} != {{Version(told["version"])}}: stop("it gave another package than its source says")
if any(Requirement(r).url for r in about.get_all("Requires-Dist") or []): stop(f"{{told['name']}} wants a package from outside PyPI")
pathlib.Path("/wheels").mkdir()
(pathlib.Path("/wheels") / made[0].name).write_bytes(made[0].read_bytes())
"""
SCRIPTS = {"fetch.py": FETCH, "make.py": MAKE, "check.py": CHECK}


def browser_stage(image: str) -> str:
    """The stage `browser`. The week in it keeps Docker from using an old Chromium from its cache."""
    return f"FROM {image} AS browser\n" + BROWSER.replace("{week}", f"{datetime.now(UTC):%G-%V}")


def python_stages(compiler: str, count: int) -> tuple[str, str]:
    """Stages that make one wheel for each needed source, and the lines that bring the wheels into the final image."""
    before, lines = "", ""
    for n in range(count):
        before += (
            f"FROM {compiler} AS fetch{n}\nCOPY fetch.py need{n}.txt /aef/\nRUN python -I /aef/fetch.py /aef/need{n}.txt\n"
            f"FROM fetch{n} AS make{n}\nCOPY make.py /aef/\nRUN mkdir /made && chown {NOBODY} /made\nUSER {NOBODY}\nENV HOME=/tmp\nRUN --network=none python -I /aef/make.py\n"
            f"FROM {compiler} AS check{n}\nCOPY check.py /aef/\nCOPY --from=fetch{n} /source.json /source.json\nCOPY --from=make{n} /made /made\nRUN --network=none python -I /aef/check.py\n"
        )
        lines += f"COPY --from=check{n} /wheels /aef-wheels\nCOPY --from=fetch{n} /source.json /aef-sources/{n}.json\n"
    return before, lines


def node_stages(compiler: str, final: str, fetch: str) -> str:
    """Install scripts run with the network off. The package list comes from before they ran."""
    rebuild = json.dumps(["npm", "rebuild", "--foreground-scripts"])
    return (
        f"FROM {final} AS fetched\n{fetch}"
        f"FROM {compiler} AS made\nCOPY --from=fetched --chown={NOBODY} /app /app\nWORKDIR /app\nUSER {NOBODY}\nENV HOME=/tmp npm_config_nodedir=/usr/local npm_config_offline=true PUPPETEER_SKIP_DOWNLOAD=true PLAYWRIGHT_SKIP_BROWSER_DOWNLOAD=1\nRUN --network=none {rebuild}\n"
        f"FROM {final}\nWORKDIR /app\nCOPY --from=made --chown=0:0 /app /app\nCOPY --from=fetched /app/package-lock.json /app/package-lock.json\n"
    )
