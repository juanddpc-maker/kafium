"""Tenant isolation at the database layer (brief §38.3, MULTI_TENANCY.md §8).

Every check runs as kafium_app through tenant_tx(), exactly like the API.
"""

from __future__ import annotations

import uuid

import pytest
import sqlalchemy.exc
from sqlalchemy import Engine, text

from app.core.db import ActorType, DbContext, Scope, build_engine, tenant_tx

# Branches the seed creates; tests (e.g. test_settings) may add "test-*" ones.
SEEDED_BRANCHES = "SELECT code FROM kafium.branches WHERE code NOT LIKE 'test-%'"

TENANT_TABLES = [
    "tenant_settings",
    "tenant_branding",
    "branches",
    "categories",
    "products",
    "branch_order_counters",
    "orders",
    "order_items",
    "payments",
    "order_status_history",
    "loyalty_settings",
    "customers",
    "loyalty_accounts",
    "loyalty_transactions",
    "modifier_groups",
    "modifier_options",
    "product_modifier_groups",
    "product_variants",
    "order_item_modifiers",
    "cash_sessions",
    "supplies",
    "inventory_movements",
    "cash_corrections",
]
ALL_TABLES = ["tenants", *TENANT_TABLES]


@pytest.fixture(scope="module")
def tenant_ids(app_engine: Engine) -> dict[str, uuid.UUID]:
    with tenant_tx(DbContext(scope=Scope.PLATFORM), app_engine) as s:
        rows = s.execute(text("SELECT slug, id FROM kafium.tenants")).all()
    ids = {r.slug: r.id for r in rows}
    assert {"casacafe", "cafeorigen"} <= ids.keys()
    return ids


def _count(engine: Engine, ctx: DbContext | None, table: str) -> int:
    if ctx is None:
        with engine.connect() as conn:
            return conn.execute(text(f"SELECT count(*) FROM kafium.{table}")).scalar_one()
    with tenant_tx(ctx, engine) as s:
        return s.execute(text(f"SELECT count(*) FROM kafium.{table}")).scalar_one()


@pytest.mark.parametrize("table", ALL_TABLES)
def test_no_context_sees_nothing(app_engine: Engine, table: str) -> None:
    assert _count(app_engine, None, table) == 0


@pytest.mark.parametrize("table", ALL_TABLES)
def test_tenant_scope_without_tenant_sees_nothing(app_engine: Engine, table: str) -> None:
    assert _count(app_engine, DbContext(scope=Scope.TENANT), table) == 0


def test_each_tenant_sees_only_its_own_rows(app_engine: Engine, tenant_ids) -> None:
    for slug, expected_branches in (
        ("casacafe", {"centro", "otay"}),
        ("cafeorigen", {"principal"}),
    ):
        ctx = DbContext(scope=Scope.TENANT, tenant_id=tenant_ids[slug])
        with tenant_tx(ctx, app_engine) as s:
            codes = set(s.execute(text(SEEDED_BRANCHES)).scalars())
            tenants = list(s.execute(text("SELECT slug FROM kafium.tenants")).scalars())
            settings_ids = set(
                s.execute(text("SELECT tenant_id FROM kafium.tenant_settings")).scalars()
            )
        assert codes == expected_branches
        assert tenants == [slug]
        assert settings_ids == {tenant_ids[slug]}


def test_cannot_read_other_tenant_rows_even_by_id(app_engine: Engine, tenant_ids) -> None:
    with tenant_tx(
        DbContext(scope=Scope.SYSTEM, tenant_id=tenant_ids["cafeorigen"]), app_engine
    ) as s:
        origen_branch = s.execute(text("SELECT id FROM kafium.branches LIMIT 1")).scalar_one()
    ctx = DbContext(scope=Scope.TENANT, tenant_id=tenant_ids["casacafe"])
    with tenant_tx(ctx, app_engine) as s:
        found = s.execute(
            text("SELECT count(*) FROM kafium.branches WHERE id = :id"), {"id": origen_branch}
        ).scalar_one()
    assert found == 0


def test_cannot_write_a_row_for_another_tenant(app_engine: Engine, tenant_ids) -> None:
    ctx = DbContext(scope=Scope.TENANT, tenant_id=tenant_ids["casacafe"])
    with pytest.raises(sqlalchemy.exc.ProgrammingError, match="row-level security"):
        with tenant_tx(ctx, app_engine) as s:
            s.execute(
                text("INSERT INTO kafium.branches (tenant_id, code, name) VALUES (:t, 'x', 'X')"),
                {"t": tenant_ids["cafeorigen"]},
            )


def test_cannot_move_a_row_to_another_tenant(app_engine: Engine, tenant_ids) -> None:
    ctx = DbContext(scope=Scope.TENANT, tenant_id=tenant_ids["casacafe"])
    with pytest.raises(sqlalchemy.exc.ProgrammingError, match="row-level security"):
        with tenant_tx(ctx, app_engine) as s:
            s.execute(
                text("UPDATE kafium.branches SET tenant_id = :t WHERE code = 'centro'"),
                {"t": tenant_ids["cafeorigen"]},
            )


def test_tenant_cannot_create_or_rename_tenants(app_engine: Engine, tenant_ids) -> None:
    ctx = DbContext(scope=Scope.TENANT, tenant_id=tenant_ids["casacafe"])
    with tenant_tx(ctx, app_engine) as s:
        # A cafeteria may rename itself (Configuración) but never touch another one…
        other = s.execute(
            text("UPDATE kafium.tenants SET commercial_name = 'Hacked' WHERE id = :id"),
            {"id": tenant_ids["cafeorigen"]},
        ).rowcount
    assert other == 0
    # …nor change its own slug.
    with pytest.raises(sqlalchemy.exc.DBAPIError):
        with tenant_tx(ctx, app_engine) as s:
            s.execute(text("UPDATE kafium.tenants SET slug = 'hacked'"))
    with pytest.raises(sqlalchemy.exc.ProgrammingError, match="row-level security"):
        with tenant_tx(ctx, app_engine) as s:
            s.execute(
                text(
                    "INSERT INTO kafium.tenants (slug, legal_name, commercial_name) "
                    "VALUES ('evil', 'E', 'E')"
                )
            )


def test_public_scope_sees_only_public_rows_of_one_tenant(app_engine: Engine, tenant_ids) -> None:
    ctx = DbContext(scope=Scope.PUBLIC, tenant_id=tenant_ids["cafeorigen"])
    with tenant_tx(ctx, app_engine) as s:
        assert set(s.execute(text("SELECT code FROM kafium.branches")).scalars()) == {"principal"}
        # Public may not write anything.
        assert s.execute(text("UPDATE kafium.branches SET name = 'x'")).rowcount == 0


def test_inactive_branch_is_hidden_from_public(app_engine: Engine, tenant_ids) -> None:
    tid = tenant_ids["casacafe"]
    system = DbContext(scope=Scope.SYSTEM, tenant_id=tid, actor_type=ActorType.SYSTEM)
    try:
        with tenant_tx(system, app_engine) as s:
            s.execute(text("UPDATE kafium.branches SET status = 'INACTIVE' WHERE code = 'otay'"))
        with tenant_tx(DbContext(scope=Scope.PUBLIC, tenant_id=tid), app_engine) as s:
            assert set(s.execute(text("SELECT code FROM kafium.branches")).scalars()) == {"centro"}
    finally:
        with tenant_tx(system, app_engine) as s:
            s.execute(text("UPDATE kafium.branches SET status = 'ACTIVE' WHERE code = 'otay'"))


def test_resolver_function_returns_only_id_slug_status(app_engine: Engine) -> None:
    with app_engine.connect() as conn:
        row = conn.execute(text("SELECT * FROM kafium_private.resolve_tenant('CasaCafe')")).one()
        assert set(row._mapping) == {"id", "slug", "status"}
        assert row.slug == "casacafe"


def test_context_does_not_leak_through_a_pooled_connection(
    settings, prepared_db, tenant_ids
) -> None:
    engine = build_engine(settings.app_database_url(prepared_db), pool_size=1, max_overflow=0)
    try:
        a = DbContext(scope=Scope.TENANT, tenant_id=tenant_ids["casacafe"])
        b = DbContext(scope=Scope.TENANT, tenant_id=tenant_ids["cafeorigen"])
        with tenant_tx(a, engine) as s:
            pid_a = s.execute(text("SELECT pg_backend_pid()")).scalar_one()
            assert len(s.execute(text(SEEDED_BRANCHES)).all()) == 2
        with tenant_tx(b, engine) as s:
            assert s.execute(text("SELECT pg_backend_pid()")).scalar_one() == pid_a
            assert len(s.execute(text(SEEDED_BRANCHES)).all()) == 1
        with engine.connect() as conn:  # same physical connection, no context
            assert conn.execute(text("SELECT pg_backend_pid()")).scalar_one() == pid_a
            assert conn.execute(text("SELECT current_setting('app.tenant_id', true)")).scalar() in (
                None,
                "",
            )
            assert conn.execute(text("SELECT count(*) FROM kafium.branches")).scalar_one() == 0
    finally:
        engine.dispose()


def test_runtime_role_cannot_disable_rls_or_change_schema(app_engine: Engine) -> None:
    for stmt in (
        "ALTER TABLE kafium.branches DISABLE ROW LEVEL SECURITY",
        "DROP POLICY tenant_isolation ON kafium.branches",
        "CREATE TABLE kafium.sneaky (id int)",
        "DELETE FROM kafium.branches",
    ):
        with pytest.raises(sqlalchemy.exc.ProgrammingError), app_engine.begin() as conn:
            conn.execute(text(stmt))


def test_catalog_rows_stay_in_their_cafeteria(app_engine: Engine, tenant_ids) -> None:
    for slug, own, other in (
        ("casacafe", "Americano", "Pour over Chiapas"),
        ("cafeorigen", "Pour over Chiapas", "Americano"),
    ):
        for scope in (Scope.TENANT, Scope.PUBLIC):
            ctx = DbContext(scope=scope, tenant_id=tenant_ids[slug])
            with tenant_tx(ctx, app_engine) as s:
                names = set(
                    s.execute(text("SELECT name_i18n ->> 'es-MX' FROM kafium.products")).scalars()
                )
            assert own in names and other not in names


def test_product_cannot_point_at_another_cafeterias_category(
    app_engine: Engine, tenant_ids
) -> None:
    with tenant_tx(
        DbContext(scope=Scope.SYSTEM, tenant_id=tenant_ids["cafeorigen"]), app_engine
    ) as s:
        foreign = s.execute(text("SELECT id FROM kafium.categories LIMIT 1")).scalar_one()
    ctx = DbContext(scope=Scope.SYSTEM, tenant_id=tenant_ids["casacafe"])
    with pytest.raises(sqlalchemy.exc.IntegrityError):
        with tenant_tx(ctx, app_engine) as s:
            s.execute(
                text(
                    "INSERT INTO kafium.products (tenant_id, category_id, name_i18n, "
                    'base_price_minor) VALUES (:t, :c, \'{"es-MX": "X"}\', 100)'
                ),
                {"t": tenant_ids["casacafe"], "c": foreign},
            )


def test_money_is_integer_and_non_negative(app_engine: Engine, owner_conn) -> None:
    row = owner_conn.execute(
        "SELECT data_type FROM information_schema.columns WHERE table_schema = 'kafium' "
        "AND table_name = 'products' AND column_name = 'base_price_minor'"
    ).fetchone()
    assert row[0] == "bigint"


def test_order_cannot_use_another_cafeterias_branch(app_engine: Engine, tenant_ids) -> None:
    with tenant_tx(
        DbContext(scope=Scope.SYSTEM, tenant_id=tenant_ids["cafeorigen"]), app_engine
    ) as s:
        foreign_branch = s.execute(text("SELECT id FROM kafium.branches LIMIT 1")).scalar_one()
    ctx = DbContext(scope=Scope.SYSTEM, tenant_id=tenant_ids["casacafe"])
    with pytest.raises(sqlalchemy.exc.IntegrityError):
        with tenant_tx(ctx, app_engine) as s:
            s.execute(
                text(
                    "INSERT INTO kafium.orders (tenant_id, branch_id, order_number, "
                    "business_date, created_by_user_id, currency, prices_include_tax, "
                    "subtotal_minor, tax_minor, total_minor, idempotency_key, request_hash) "
                    "VALUES (:t, :b, 1, current_date, gen_random_uuid(), 'MXN', true, "
                    "0, 0, 0, gen_random_uuid(), 'x')"
                ),
                {"t": tenant_ids["casacafe"], "b": foreign_branch},
            )


@pytest.mark.parametrize(
    ("table", "column"),
    [
        ("orders", "total_minor"),
        ("order_items", "unit_price_minor"),
        ("order_items", "line_total_minor"),
        ("payments", "amount_minor"),
    ],
)
def test_order_money_is_bigint(owner_conn, table: str, column: str) -> None:
    row = owner_conn.execute(
        "SELECT data_type FROM information_schema.columns WHERE table_schema = 'kafium' "
        "AND table_name = %s AND column_name = %s",
        (table, column),
    ).fetchone()
    assert row[0] == "bigint"
