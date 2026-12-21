"""Isolation of the identity tables at the database layer, as kafium_app."""

from __future__ import annotations

import uuid

import pytest
import sqlalchemy.exc
from sqlalchemy import Engine, text

from app.core.db import DbContext, Scope, tenant_tx

TENANT_IDENTITY_TABLES = ["tenant_users", "roles", "role_permissions", "tenant_user_roles"]
SESSION_TABLES = ["user_sessions", "refresh_tokens", "login_attempts"]
ALL = [*TENANT_IDENTITY_TABLES, *SESSION_TABLES, "platform_users", "platform_role_permissions"]


@pytest.fixture(scope="module")
def tids(app_engine: Engine) -> dict[str, uuid.UUID]:
    with tenant_tx(DbContext(scope=Scope.PLATFORM), app_engine) as s:
        return {r.slug: r.id for r in s.execute(text("SELECT slug, id FROM kafium.tenants"))}


def _count(engine: Engine, ctx: DbContext | None, sql: str) -> int:
    if ctx is None:
        with engine.connect() as conn:
            return conn.execute(text(sql)).scalar_one()
    with tenant_tx(ctx, engine) as s:
        return s.execute(text(sql)).scalar_one()


@pytest.mark.parametrize("table", ALL)
def test_no_context_sees_no_identity_rows(app_engine: Engine, table: str) -> None:
    assert _count(app_engine, None, f"SELECT count(*) FROM kafium.{table}") == 0


@pytest.mark.parametrize("scope", [Scope.TENANT, Scope.AUTH, Scope.PUBLIC])
def test_public_and_tenantless_scopes_see_no_tenant_accounts(
    app_engine: Engine, scope: Scope
) -> None:
    # AUTH without a tenant is the Control login: it must not see tenant accounts.
    assert (
        _count(app_engine, DbContext(scope=scope), "SELECT count(*) FROM kafium.tenant_users") == 0
    )


@pytest.mark.parametrize("scope", [Scope.TENANT, Scope.AUTH])
def test_each_tenant_sees_only_its_own_accounts(app_engine: Engine, tids, scope: Scope) -> None:
    for slug, expected in (("casacafe", {"admin", "cajero"}), ("cafeorigen", {"admin"})):
        with tenant_tx(DbContext(scope=scope, tenant_id=tids[slug]), app_engine) as s:
            names = set(
                s.execute(
                    text(
                        "SELECT username_normalized FROM kafium.tenant_users "
                        "WHERE username_normalized IN ('admin', 'cajero')"
                    )
                ).scalars()
            )
            tenant_ids = set(s.execute(text("SELECT tenant_id FROM kafium.tenant_users")).scalars())
        assert names == expected
        assert tenant_ids == {tids[slug]}


def test_public_menu_scope_sees_no_accounts_of_its_tenant(app_engine: Engine, tids) -> None:
    ctx = DbContext(scope=Scope.PUBLIC, tenant_id=tids["casacafe"])
    for table in ALL:
        assert _count(app_engine, ctx, f"SELECT count(*) FROM kafium.{table}") == 0, table


@pytest.mark.parametrize("scope", [Scope.TENANT, Scope.AUTH, Scope.SYSTEM])
def test_tenant_scopes_never_see_platform_accounts(app_engine: Engine, tids, scope: Scope) -> None:
    ctx = DbContext(scope=scope, tenant_id=tids["casacafe"])
    assert _count(app_engine, ctx, "SELECT count(*) FROM kafium.platform_users") == 0
    assert (
        _count(app_engine, ctx, "SELECT count(*) FROM kafium.user_sessions WHERE tenant_id IS NULL")
        == 0
    )


def test_platform_scope_sees_no_tenant_accounts(app_engine: Engine) -> None:
    ctx = DbContext(scope=Scope.PLATFORM)
    assert _count(app_engine, ctx, "SELECT count(*) FROM kafium.tenant_users") == 0
    assert _count(app_engine, ctx, "SELECT count(*) FROM kafium.platform_users") >= 1


def test_cannot_create_an_account_in_another_tenant(app_engine: Engine, tids) -> None:
    ctx = DbContext(scope=Scope.AUTH, tenant_id=tids["casacafe"])
    with pytest.raises(sqlalchemy.exc.ProgrammingError, match="row-level security"):
        with tenant_tx(ctx, app_engine) as s:
            s.execute(
                text(
                    "INSERT INTO kafium.tenant_users (tenant_id, kind, username, "
                    "username_normalized) VALUES (:t, 'STAFF', 'intruder', 'intruder')"
                ),
                {"t": tids["cafeorigen"]},
            )


def test_cannot_assign_another_tenants_role(app_engine: Engine, tids) -> None:
    # Composite FKs: a Casa Café user can't get a Café Origen role even in system scope.
    with tenant_tx(DbContext(scope=Scope.SYSTEM, tenant_id=tids["cafeorigen"]), app_engine) as s:
        origen_role = s.execute(
            text("SELECT id FROM kafium.roles WHERE key = 'owner'")
        ).scalar_one()
    with pytest.raises(sqlalchemy.exc.IntegrityError):
        with tenant_tx(DbContext(scope=Scope.SYSTEM, tenant_id=tids["casacafe"]), app_engine) as s:
            uid = s.execute(
                text("SELECT id FROM kafium.tenant_users WHERE username_normalized = 'cajero'")
            ).scalar_one()
            s.execute(
                text(
                    "INSERT INTO kafium.tenant_user_roles (tenant_id, tenant_user_id, role_id) "
                    "VALUES (:t, :u, :r)"
                ),
                {"t": tids["casacafe"], "u": uid, "r": origen_role},
            )


def test_login_attempts_are_append_only(app_engine: Engine, tids) -> None:
    ctx = DbContext(scope=Scope.AUTH, tenant_id=tids["casacafe"])
    with tenant_tx(ctx, app_engine) as s:
        s.execute(
            text(
                "INSERT INTO kafium.login_attempts (scope, tenant_id, identifier_hash, success) "
                "VALUES ('TENANT', :t, :h, false)"
            ),
            {"t": tids["casacafe"], "h": b"\x00" * 32},
        )
    with pytest.raises(sqlalchemy.exc.DBAPIError):
        with tenant_tx(ctx, app_engine) as s:
            s.execute(text("DELETE FROM kafium.login_attempts"))


def test_runtime_role_cannot_delete_accounts_or_sessions(app_engine: Engine, tids) -> None:
    ctx = DbContext(scope=Scope.SYSTEM, tenant_id=tids["casacafe"])
    for table in ("tenant_users", "user_sessions", "refresh_tokens"):
        with pytest.raises(sqlalchemy.exc.ProgrammingError, match="permission denied"):
            with tenant_tx(ctx, app_engine) as s:
                s.execute(text(f"DELETE FROM kafium.{table}"))
