"""Catalog checks that run in CI: runtime role is powerless, every table has RLS."""

from __future__ import annotations

import psycopg
from sqlalchemy import Engine, text


def test_runtime_role_has_no_superpowers(app_engine: Engine) -> None:
    with app_engine.connect() as conn:
        row = conn.execute(
            text(
                "SELECT current_user, rolsuper, rolbypassrls, rolcreatedb, rolcreaterole "
                "FROM pg_roles WHERE rolname = current_user"
            )
        ).one()
    assert row.current_user == "kafium_app"
    assert (row.rolsuper, row.rolbypassrls, row.rolcreatedb, row.rolcreaterole) == (
        False,
        False,
        False,
        False,
    )


def test_runtime_role_owns_nothing(owner_conn: psycopg.Connection) -> None:
    owned = owner_conn.execute(
        "SELECT n.nspname || '.' || c.relname FROM pg_class c "
        "JOIN pg_namespace n ON n.oid = c.relnamespace "
        "WHERE pg_get_userbyid(c.relowner) = 'kafium_app'"
    ).fetchall()
    assert owned == []
    schemas = owner_conn.execute(
        "SELECT nspname FROM pg_namespace WHERE pg_get_userbyid(nspowner) = 'kafium_app'"
    ).fetchall()
    assert schemas == []


def test_every_kafium_table_has_forced_rls_and_a_policy(owner_conn: psycopg.Connection) -> None:
    rows = owner_conn.execute(
        """
        SELECT c.relname, c.relrowsecurity, c.relforcerowsecurity,
               (SELECT count(*) FROM pg_policy p WHERE p.polrelid = c.oid) AS policies
        FROM pg_class c JOIN pg_namespace n ON n.oid = c.relnamespace
        WHERE n.nspname = 'kafium' AND c.relkind IN ('r', 'p')
        ORDER BY c.relname
        """
    ).fetchall()
    assert rows, "expected tables in schema kafium"
    bad = [r[0] for r in rows if not (r[1] and r[2] and r[3] > 0)]
    assert bad == [], f"tables without enabled+forced RLS and a policy: {bad}"


def test_tenant_tables_have_tenant_id_and_composite_unique(owner_conn: psycopg.Connection) -> None:
    # Tables with an `id` and a `tenant_id` must expose UNIQUE (tenant_id, id)
    # so children can use composite, tenant-safe foreign keys.
    rows = owner_conn.execute(
        """
        SELECT c.relname,
               EXISTS (
                 SELECT 1 FROM pg_index i
                 WHERE i.indrelid = c.oid AND i.indisunique
                   AND (SELECT array_agg(a.attname::text ORDER BY a.attname)
                        FROM unnest(i.indkey) k JOIN pg_attribute a
                          ON a.attrelid = c.oid AND a.attnum = k) = ARRAY['id', 'tenant_id']
               ) AS has_composite
        FROM pg_class c JOIN pg_namespace n ON n.oid = c.relnamespace
        WHERE n.nspname = 'kafium' AND c.relkind = 'r'
          AND EXISTS (SELECT 1 FROM pg_attribute WHERE attrelid = c.oid AND attname = 'tenant_id')
          AND EXISTS (SELECT 1 FROM pg_attribute WHERE attrelid = c.oid AND attname = 'id')
        """
    ).fetchall()
    missing = [r[0] for r in rows if not r[1]]
    assert missing == []


def test_nothing_lives_in_public_schema(owner_conn: psycopg.Connection) -> None:
    rows = owner_conn.execute(
        "SELECT relname FROM pg_class c JOIN pg_namespace n ON n.oid = c.relnamespace "
        "WHERE n.nspname = 'public' AND c.relkind IN ('r', 'v', 'm', 'S')"
    ).fetchall()
    assert rows == []
