from __future__ import annotations

from sqlalchemy import Engine, text

from app.cli.seed import seed
from app.core.config import ConfigurationError, Settings
from app.core.db import DbContext, Scope, tenant_tx
from app.core.local_guard import assert_local_dev_database

# The demo cafeterias only: Kafium Control tests create other ones in the test DB.
DEMO = "SELECT id FROM kafium.tenants WHERE slug IN ('casacafe', 'cafeorigen')"


def _counts(engine: Engine) -> tuple[int, int, int, int]:
    with tenant_tx(DbContext(scope=Scope.PLATFORM), engine) as s:
        tenants = s.execute(text(f"SELECT count(*) FROM ({DEMO}) d")).scalar_one()
        settings = s.execute(
            text(f"SELECT count(*) FROM kafium.tenant_settings WHERE tenant_id IN ({DEMO})")
        ).scalar_one()
        branding = s.execute(
            text(f"SELECT count(*) FROM kafium.tenant_branding WHERE tenant_id IN ({DEMO})")
        ).scalar_one()
        ids = list(s.execute(text(DEMO)).scalars())
    branches = 0
    for tid in ids:
        with tenant_tx(DbContext(scope=Scope.SYSTEM, tenant_id=tid), engine) as s:
            branches += s.execute(
                text("SELECT count(*) FROM kafium.branches WHERE code NOT LIKE 'test-%'")
            ).scalar_one()
    return tenants, settings, branding, branches


def test_seed_is_idempotent(app_engine: Engine) -> None:
    before = _counts(app_engine)
    assert before == (2, 2, 2, 3)
    created = seed(app_engine, log=lambda *_: None)
    assert created == {"tenants": 0, "branches": 0, "users": 0, "products": 0}
    assert _counts(app_engine) == before


def test_seed_guard_refuses_non_local_or_non_dev(settings: Settings) -> None:
    import pytest

    with pytest.raises(ConfigurationError):
        assert_local_dev_database(settings, "kafium")  # no _dev/_test suffix
    prod = settings.model_copy(update={"app_env": "production"})
    with pytest.raises(ConfigurationError):
        assert_local_dev_database(prod, "kafium_dev")
    remote = settings.model_copy(update={"local_database_host": "db.example.com"})
    with pytest.raises(ConfigurationError):
        assert_local_dev_database(remote, "kafium_dev")
