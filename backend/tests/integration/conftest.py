"""Integration fixtures: real PostgreSQL (kafium_test) and Mailpit.

The session fixture bootstraps roles, migrates and seeds kafium_test exactly
like the scripts do, so these tests exercise the real setup path.
"""

from __future__ import annotations

from collections.abc import Iterator

import psycopg
import pytest
from sqlalchemy import Engine

from app.cli import db as db_cli
from app.cli.seed import seed
from app.core.config import Settings, get_settings
from app.core.db import build_engine
from app.core.migrations import to_psycopg_url

TEST_DB = "kafium_test"


@pytest.fixture(scope="session")
def settings() -> Settings:
    s = get_settings()
    assert s.local_database_name == TEST_DB, "integration tests must use kafium_test"
    return s


@pytest.fixture(scope="session")
def prepared_db(settings: Settings) -> str:
    try:
        db_cli.bootstrap(settings)
    except psycopg.OperationalError as exc:
        pytest.fail(
            "PostgreSQL is not reachable. Start the local services first "
            "(scripts/start-local.ps1 or `docker compose up -d --wait`). "
            f"({exc.__class__.__name__})"
        )
    db_cli.run_migrate(settings, TEST_DB)
    return TEST_DB


@pytest.fixture(scope="session")
def app_engine(settings: Settings, prepared_db: str) -> Iterator[Engine]:
    engine = build_engine(settings.app_database_url(prepared_db))
    seed(engine, log=lambda *_: None)
    yield engine
    engine.dispose()


@pytest.fixture(scope="session")
def owner_conn(settings: Settings, prepared_db: str) -> Iterator[psycopg.Connection]:
    with psycopg.connect(
        to_psycopg_url(settings.migration_database_url(prepared_db)), autocommit=True
    ) as conn:
        yield conn


@pytest.fixture
def admin_conn(settings: Settings) -> Iterator[psycopg.Connection]:
    with psycopg.connect(to_psycopg_url(settings.admin_database_url()), autocommit=True) as conn:
        yield conn
