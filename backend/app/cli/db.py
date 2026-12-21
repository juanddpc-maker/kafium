"""Database commands.

    python -m app.cli.db bootstrap            # local only: roles + kafium_dev/kafium_test
    python -m app.cli.db migrate [--database kafium_test]
    python -m app.cli.db status  [--database kafium_test]
    python -m app.cli.db reset --confirm kafium_dev   # local only, destructive

``bootstrap`` and ``reset`` use the local container's superuser and refuse to
run against anything that is not a local *_dev / *_test database. ``migrate``
and ``status`` also work in Supabase mode (as kafium_owner).
"""

from __future__ import annotations

import argparse
import sys

import psycopg
from psycopg import sql

from app.core.config import ConfigurationError, DatabaseMode, Settings, get_settings
from app.core.local_guard import assert_local_dev_database
from app.core.migrations import MigrationError, migrate, status, to_psycopg_url

RUNTIME_ROLES = {
    # role -> settings attribute holding its password
    "kafium_owner": "kafium_owner_password",
    "kafium_app": "kafium_app_password",
}
# kafium_e2e_test is recreated by `kafium_dev.py test` for the Playwright run,
# so end-to-end tests never touch (or fill) the owner's kafium_dev data.
LOCAL_DATABASES = ("kafium_dev", "kafium_test", "kafium_e2e_test")


def _admin(settings: Settings, database: str = "postgres") -> psycopg.Connection:
    return psycopg.connect(to_psycopg_url(settings.admin_database_url(database)), autocommit=True)


def bootstrap(settings: Settings) -> None:
    databases = sorted({settings.local_database_name, *LOCAL_DATABASES})
    for db in databases:
        assert_local_dev_database(settings, db)
    with _admin(settings) as conn:
        for role, attr in RUNTIME_ROLES.items():
            secret = getattr(settings, attr)
            if secret is None:
                raise ConfigurationError(f"{attr.upper()} is missing from .env")
            exists = conn.execute("SELECT 1 FROM pg_roles WHERE rolname = %s", (role,)).fetchone()
            verb = "ALTER" if exists else "CREATE"
            conn.execute(
                sql.SQL(
                    "{} ROLE {} WITH LOGIN PASSWORD {} NOSUPERUSER NOCREATEDB NOCREATEROLE "
                    "NOBYPASSRLS NOREPLICATION"
                ).format(
                    sql.SQL(verb), sql.Identifier(role), sql.Literal(secret.get_secret_value())
                )
            )
            print(f"role {role}: {'updated' if exists else 'created'}")
        for db in databases:
            exists = conn.execute("SELECT 1 FROM pg_database WHERE datname = %s", (db,)).fetchone()
            if not exists:
                conn.execute(
                    sql.SQL("CREATE DATABASE {} OWNER kafium_owner ENCODING 'UTF8'").format(
                        sql.Identifier(db)
                    )
                )
                print(f"database {db}: created")
            else:
                print(f"database {db}: exists")
            _harden_database(settings, db)


def _harden_database(settings: Settings, db: str) -> None:
    ident = sql.Identifier(db)
    with _admin(settings, db) as conn:
        conn.execute(sql.SQL("REVOKE ALL ON DATABASE {} FROM PUBLIC").format(ident))
        conn.execute(sql.SQL("GRANT CONNECT, TEMPORARY ON DATABASE {} TO kafium_app").format(ident))
        conn.execute(sql.SQL("GRANT ALL ON DATABASE {} TO kafium_owner").format(ident))
        conn.execute("REVOKE ALL ON SCHEMA public FROM PUBLIC")


def reset(settings: Settings, database: str, confirm: str | None) -> None:
    assert_local_dev_database(settings, database)
    if confirm != database:
        raise ConfigurationError(f"Pass --confirm {database} to drop and recreate it.")
    with _admin(settings) as conn:
        conn.execute(
            sql.SQL("DROP DATABASE IF EXISTS {} WITH (FORCE)").format(sql.Identifier(database))
        )
        print(f"database {database}: dropped")
    bootstrap(settings)
    run_migrate(settings, database)


def run_migrate(settings: Settings, database: str | None) -> None:
    applied = migrate(settings.migration_database_url(database), settings.migrations_dir)
    print(f"migrations applied: {len(applied)}" + (f" ({', '.join(applied)})" if applied else ""))


def run_status(settings: Settings, database: str | None) -> int:
    st = status(settings.migration_database_url(database), settings.migrations_dir)
    print(f"applied: {len(st.applied)}  pending: {len(st.pending)}")
    for name in st.pending:
        print(f"  pending {name}")
    return 0 if st.is_current else 1


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="python -m app.cli.db")
    sub = parser.add_subparsers(dest="cmd", required=True)
    sub.add_parser("bootstrap")
    for name in ("migrate", "status"):
        p = sub.add_parser(name)
        p.add_argument("--database")
    p = sub.add_parser("reset")
    p.add_argument("--database")
    p.add_argument("--confirm")
    args = parser.parse_args(argv)

    try:
        settings = get_settings()
        if (
            args.cmd in ("migrate", "status")
            and args.database
            and settings.database_mode != DatabaseMode.LOCAL
        ):
            raise ConfigurationError("--database is only for local databases.")
        if args.cmd == "bootstrap":
            bootstrap(settings)
        elif args.cmd == "migrate":
            run_migrate(settings, args.database)
        elif args.cmd == "status":
            return run_status(settings, args.database)
        elif args.cmd == "reset":
            reset(settings, args.database or settings.local_database_name, args.confirm)
    except (ConfigurationError, MigrationError) as exc:
        print(f"error: {exc}", file=sys.stderr)
        return 2
    except psycopg.OperationalError as exc:
        print(f"error: cannot connect to the database: {exc}", file=sys.stderr)
        return 3
    return 0


if __name__ == "__main__":
    sys.exit(main())
