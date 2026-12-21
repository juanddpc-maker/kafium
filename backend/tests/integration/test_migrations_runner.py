from __future__ import annotations

import uuid
from pathlib import Path

import psycopg
import pytest
from psycopg import sql

from app.core.config import Settings
from app.core.migrations import MigrationError, migrate, status


@pytest.fixture
def scratch_db(settings: Settings, admin_conn: psycopg.Connection, prepared_db: str):
    name = f"kafium_scratch_{uuid.uuid4().hex[:8]}_test"
    admin_conn.execute(
        sql.SQL("CREATE DATABASE {} OWNER kafium_owner").format(sql.Identifier(name))
    )
    try:
        yield settings.migration_database_url(name)
    finally:
        admin_conn.execute(
            sql.SQL("DROP DATABASE IF EXISTS {} WITH (FORCE)").format(sql.Identifier(name))
        )


def test_apply_is_idempotent_and_detects_edits(scratch_db: str, tmp_path: Path) -> None:
    (tmp_path / "0001_a.sql").write_text("CREATE TABLE a (id int);")
    (tmp_path / "0002_b.sql").write_text("CREATE TABLE b (id int);")
    assert migrate(scratch_db, tmp_path, log=lambda *_: None) == ["0001_a.sql", "0002_b.sql"]
    assert migrate(scratch_db, tmp_path, log=lambda *_: None) == []
    assert status(scratch_db, tmp_path).is_current

    (tmp_path / "0001_a.sql").write_text("CREATE TABLE a (id bigint);")
    with pytest.raises(MigrationError, match="checksum mismatch"):
        migrate(scratch_db, tmp_path, log=lambda *_: None)


def test_failed_migration_rolls_back_and_is_not_recorded(scratch_db: str, tmp_path: Path) -> None:
    (tmp_path / "0001_ok.sql").write_text("CREATE TABLE ok (id int);")
    (tmp_path / "0002_broken.sql").write_text("CREATE TABLE half (id int); SELECT broken syntax;")
    with pytest.raises(psycopg.errors.Error):
        migrate(scratch_db, tmp_path, log=lambda *_: None)
    st = status(scratch_db, tmp_path)
    assert st.applied == ["0001_ok.sql"]
    assert st.pending == ["0002_broken.sql"]
    with psycopg.connect(scratch_db.replace("+psycopg", "")) as conn:
        assert conn.execute("SELECT to_regclass('half')").fetchone()[0] is None


def test_repository_migrations_apply_on_a_clean_database(
    scratch_db: str, settings: Settings
) -> None:
    applied = migrate(scratch_db, settings.migrations_dir, log=lambda *_: None)
    assert applied[0] == "0001_schemas_and_grants.sql"
    assert migrate(scratch_db, settings.migrations_dir, log=lambda *_: None) == []
