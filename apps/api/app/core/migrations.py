"""Kafium's migration runner: the single schema ledger in every environment.

Applies ``supabase/migrations/NNNN_name.sql`` in order, each file in its own
transaction, and records filename + SHA-256 in
``kafium_meta.schema_migrations``. A file that was already applied and then
edited is an error: write a new migration instead.
"""

from __future__ import annotations

import hashlib
import re
from dataclasses import dataclass
from pathlib import Path

import psycopg

MIGRATION_NAME = re.compile(r"^(\d{4})_[a-z0-9_]+\.sql$")
LOCK_KEY = 7_316_001  # arbitrary constant for pg_advisory_lock

BOOTSTRAP_SQL = """
CREATE SCHEMA IF NOT EXISTS kafium_meta;
CREATE TABLE IF NOT EXISTS kafium_meta.schema_migrations (
    filename    text PRIMARY KEY,
    checksum    text NOT NULL,
    applied_at  timestamptz NOT NULL DEFAULT now(),
    applied_by  text NOT NULL DEFAULT current_user
);
"""


class MigrationError(RuntimeError):
    pass


@dataclass(frozen=True)
class MigrationFile:
    filename: str
    path: Path
    checksum: str

    @property
    def sql(self) -> str:
        return self.path.read_text(encoding="utf-8")


@dataclass(frozen=True)
class MigrationStatus:
    applied: list[str]
    pending: list[str]

    @property
    def is_current(self) -> bool:
        return not self.pending


def to_psycopg_url(url: str) -> str:
    return url.replace("postgresql+psycopg://", "postgresql://", 1)


def checksum_of(path: Path) -> str:
    # Normalise line endings so a Windows checkout produces the same checksum.
    data = path.read_bytes().replace(b"\r\n", b"\n")
    return hashlib.sha256(data).hexdigest()


def discover(migrations_dir: Path) -> list[MigrationFile]:
    if not migrations_dir.is_dir():
        raise MigrationError(f"Migrations directory not found: {migrations_dir}")
    files: list[MigrationFile] = []
    seen_numbers: dict[str, str] = {}
    for path in sorted(migrations_dir.glob("*.sql")):
        match = MIGRATION_NAME.match(path.name)
        if not match:
            raise MigrationError(
                f"Bad migration filename {path.name!r}: expected NNNN_lower_snake.sql"
            )
        number = match.group(1)
        if number in seen_numbers:
            raise MigrationError(
                f"Duplicate migration number {number}: {seen_numbers[number]} and {path.name}"
            )
        seen_numbers[number] = path.name
        files.append(MigrationFile(path.name, path, checksum_of(path)))
    return files


def _applied(conn: psycopg.Connection) -> dict[str, str]:
    rows = conn.execute(
        "SELECT filename, checksum FROM kafium_meta.schema_migrations ORDER BY filename"
    ).fetchall()
    return {r[0]: r[1] for r in rows}


def _verify(files: list[MigrationFile], applied: dict[str, str]) -> list[MigrationFile]:
    on_disk = {f.filename: f for f in files}
    missing = sorted(set(applied) - set(on_disk))
    if missing:
        raise MigrationError(f"Applied migrations missing on disk: {', '.join(missing)}")
    for name, checksum in applied.items():
        if on_disk[name].checksum != checksum:
            raise MigrationError(
                f"Migration {name} was changed after it was applied (checksum mismatch). "
                "Never edit an applied migration; add a new one."
            )
    pending = [f for f in files if f.filename not in applied]
    if pending and applied and pending[0].filename < max(applied):
        raise MigrationError(
            f"Migration {pending[0].filename} sorts before already-applied "
            f"{max(applied)}. Renumber it after the latest applied migration."
        )
    return pending


def migrate(url: str, migrations_dir: Path, log=print) -> list[str]:
    """Apply pending migrations. Returns the filenames applied."""
    files = discover(migrations_dir)
    applied_now: list[str] = []
    with psycopg.connect(to_psycopg_url(url), autocommit=True) as conn:
        conn.execute("SELECT pg_advisory_lock(%s)", (LOCK_KEY,))
        try:
            with conn.transaction():
                conn.execute(BOOTSTRAP_SQL)
            pending = _verify(files, _applied(conn))
            for mf in pending:
                log(f"applying {mf.filename}")
                with conn.transaction():
                    conn.execute(mf.sql)
                    conn.execute(
                        "INSERT INTO kafium_meta.schema_migrations (filename, checksum) "
                        "VALUES (%s, %s)",
                        (mf.filename, mf.checksum),
                    )
                applied_now.append(mf.filename)
        finally:
            conn.execute("SELECT pg_advisory_unlock(%s)", (LOCK_KEY,))
    return applied_now


def status_from_applied(files: list[MigrationFile], applied: dict[str, str]) -> MigrationStatus:
    pending = _verify(files, applied)
    return MigrationStatus(applied=sorted(applied), pending=[f.filename for f in pending])


def status(url: str, migrations_dir: Path) -> MigrationStatus:
    files = discover(migrations_dir)
    with psycopg.connect(to_psycopg_url(url)) as conn:
        exists = conn.execute(
            "SELECT to_regclass('kafium_meta.schema_migrations') IS NOT NULL"
        ).fetchone()
        applied = _applied(conn) if exists and exists[0] else {}
    return status_from_applied(files, applied)
