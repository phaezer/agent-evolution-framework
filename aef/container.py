"""The database container: started by `aef up`, stopped by `aef down`. The data stays in a Docker volume."""

from __future__ import annotations

import os
import secrets
import shutil
import subprocess
from pathlib import Path

COMPOSE = Path(__file__).parent / "docker-compose.yml"


def read_login(home: Path) -> dict[str, str]:
    file = home / "admin.env"
    if not file.exists():
        raise RuntimeError("No database administrator login found. Run `aef up`.")
    return dict(line.split("=", 1) for line in file.read_text().split() if "=" in line)


def _docker(*args: str, login: dict[str, str] | None = None, quiet: bool = False) -> bool:
    if not shutil.which("docker"):
        raise RuntimeError("Docker was not found. Install it and start it, then run this again.")
    # The saved login wins over variables of the same name in the shell.
    done = subprocess.run(["docker", *args], env={**os.environ, **(login or {})}, capture_output=quiet, check=False)
    return done.returncode == 0


def up(home: Path) -> None:
    """Start the database. Safe to run again."""
    if not _docker("info", quiet=True):
        raise RuntimeError("Docker does not answer. Start it, then run this again.")
    home.mkdir(parents=True, exist_ok=True, mode=0o700)
    file = home / "admin.env"
    if not file.exists():
        if _docker("volume", "inspect", "aef_data", quiet=True):
            raise RuntimeError(f"The aef_data volume exists, but {file}, which holds its password, does not. Restore that file, or set AEF_HOME to the folder that has it.")
        # pi-lens-ignore: python-path-traversal -- a fixed name in AEF's own folder, and it must not exist yet
        with os.fdopen(os.open(file, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600), "w") as out:
            out.write(f"POSTGRES_PASSWORD={secrets.token_hex(24)}\nAEF_PORT={os.environ.get('AEF_PORT', '5439')}\n")
    if not _docker("compose", "-f", str(COMPOSE), "up", "-d", "--wait", login=read_login(home)):
        raise RuntimeError("Docker could not start the database. Its message is above.")


def down(home: Path) -> None:
    if not _docker("compose", "-f", str(COMPOSE), "down", login=read_login(home)):
        raise RuntimeError("Docker could not stop the database. Its message is above.")
