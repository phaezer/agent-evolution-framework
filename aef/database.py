"""Database setup and the two roles. The agent role can read and add. Only the owner role can add decisions."""

from __future__ import annotations

import json
import os
import secrets
from pathlib import Path
from typing import Any

import psycopg
from psycopg import sql
from psycopg.conninfo import conninfo_to_dict, make_conninfo

MIGRATIONS = Path(__file__).parent / "core" / "memory" / "migrations"


def _run(conn: psycopg.Connection[Any], statement: sql.Composed) -> None:
    """Names and values cannot be parameters in these statements, so psycopg quotes them."""
    # pi-lens-ignore: python-sql-injection -- only takes what psycopg composed and quoted
    conn.execute(statement)


class Database:
    def __init__(self, home: Path) -> None:
        self.file = home / "settings.json"

    @property
    def settings(self) -> dict[str, Any]:
        if not self.file.exists():
            raise RuntimeError(f"{self.file.parent} is not set up yet. Run `aef up`.")
        # pi-lens-ignore: unchecked-throwing-call-python -- without readable settings nothing may go on
        return json.loads(self.file.read_text())

    def dsn(self, role: str, password: str) -> str:
        settings = self.settings
        return make_conninfo(settings["server"], dbname=settings["database"], user=f"{settings['database']}_{role}", password=password, connect_timeout=5)

    def agent(self) -> str:
        return self.dsn("agent", self.settings["agent_password"])

    def setup(self, admin: str, database: str) -> None:
        """Create the database, its roles and its tables. Safe to run again."""
        server = {k: str(v) for k, v in conninfo_to_dict(admin).items() if k in ("host", "port")}
        if not self.file.exists():
            # pi-lens-ignore: python-path-traversal -- AEF's own settings file, and it must not exist yet
            handle = os.open(self.file, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)
            with os.fdopen(handle, "w") as file:
                json.dump({"server": make_conninfo(**server), "database": database, "agent_password": secrets.token_urlsafe(32)}, file, indent=2)
        settings = self.settings
        name = settings["database"]
        agent, owner = sql.Identifier(f"{name}_agent"), sql.Identifier(f"{name}_owner")
        with psycopg.connect(admin, autocommit=True) as conn:
            for role in (f"{name}_agent", f"{name}_owner"):
                if not conn.execute("SELECT 1 FROM pg_roles WHERE rolname = %s", [role]).fetchone():
                    _run(conn, sql.SQL("CREATE ROLE {} LOGIN").format(sql.Identifier(role)))
            _run(conn, sql.SQL("ALTER ROLE {} PASSWORD {}").format(agent, sql.Literal(settings["agent_password"])))
            if not conn.execute("SELECT 1 FROM pg_database WHERE datname = %s", [name]).fetchone():
                _run(conn, sql.SQL("CREATE DATABASE {}").format(sql.Identifier(name)))
            _run(conn, sql.SQL("REVOKE ALL ON DATABASE {} FROM PUBLIC").format(sql.Identifier(name)))
            _run(conn, sql.SQL("GRANT CONNECT ON DATABASE {} TO {}, {}").format(sql.Identifier(name), agent, owner))
        with psycopg.connect(make_conninfo(admin, dbname=name)) as conn:
            conn.execute("CREATE EXTENSION IF NOT EXISTS vector")
            conn.execute("CREATE TABLE IF NOT EXISTS schema_version (version text PRIMARY KEY, applied_at timestamptz NOT NULL DEFAULT now())")
            applied = {row[0] for row in conn.execute("SELECT version FROM schema_version")}
            for file in sorted(MIGRATIONS.glob("*.sql")):
                if file.stem not in applied:
                    # pi-lens-ignore: python-sql-injection -- the migrations that ship with AEF
                    conn.execute(file.read_text().encode())
                    conn.execute("INSERT INTO schema_version (version) VALUES (%s)", [file.stem])
            conn.execute("REVOKE ALL ON SCHEMA public FROM PUBLIC")
            _run(conn, sql.SQL("GRANT USAGE ON SCHEMA public TO {}, {}").format(agent, owner))
            _run(conn, sql.SQL("GRANT SELECT ON ALL TABLES IN SCHEMA public TO {}, {}").format(agent, owner))
            _run(conn, sql.SQL("GRANT INSERT ON sessions, evidence, memories, proposals, audit, trials, experiments, mcp_builds, mcp_calls TO {}, {}").format(agent, owner))
            _run(conn, sql.SQL("GRANT UPDATE ON sessions TO {}").format(agent))
            _run(conn, sql.SQL("GRANT UPDATE (recovered) ON evidence TO {}").format(agent))
            _run(conn, sql.SQL("GRANT INSERT ON decisions TO {}").format(owner))

    def set_owner_password(self, admin: str, password: str) -> None:
        role = sql.Identifier(f"{self.settings['database']}_owner")
        with psycopg.connect(admin, autocommit=True) as conn:
            _run(conn, sql.SQL("ALTER ROLE {} PASSWORD {}").format(role, sql.Literal(password)))
