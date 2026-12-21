"""Guards for commands that may only ever touch a local development database."""

from __future__ import annotations

from app.core.config import ConfigurationError, DatabaseMode, Settings, is_local_host

LOCAL_DB_SUFFIXES = ("_dev", "_test")


def assert_local_dev_database(settings: Settings, database: str) -> None:
    """Refuse unless this is a local, non-production, *_dev / *_test database."""
    if not settings.is_dev_like:
        raise ConfigurationError(
            f"Refusing: APP_ENV={settings.app_env}. Only development/test may run this."
        )
    if settings.database_mode != DatabaseMode.LOCAL:
        raise ConfigurationError("Refusing: DATABASE_MODE is not 'local'.")
    if not is_local_host(settings.local_database_host):
        raise ConfigurationError(
            f"Refusing: database host {settings.local_database_host!r} is not local."
        )
    if not database.endswith(LOCAL_DB_SUFFIXES):
        raise ConfigurationError(
            f"Refusing: database {database!r} does not end with {' or '.join(LOCAL_DB_SUFFIXES)}."
        )
