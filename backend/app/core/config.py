"""Application settings and the database/storage safety rules.

Every rule here exists so that Kafium never quietly talks to the wrong
database or the wrong storage:

* ``DATABASE_MODE`` is explicit. In development and test it defaults to
  ``local``; in staging and production it must be set, and ``local`` is refused.
* A configured remote database is never replaced by a local one (or the other
  way round) when a connection fails: there is no fallback code path.
* In development and test, a non-local database host is refused unless
  ``ALLOW_REMOTE_DB_IN_DEV`` is set, so a laptop cannot touch production by
  accident.
"""

from __future__ import annotations

import os
from enum import StrEnum
from functools import lru_cache
from pathlib import Path
from urllib.parse import quote, urlsplit

from pydantic import Field, SecretStr, model_validator
from pydantic_settings import BaseSettings, SettingsConfigDict


def _find_repo_root() -> Path:
    override = os.environ.get("KAFIUM_ROOT")
    if override:
        return Path(override).resolve()
    # backend/app/core/config.py -> repo root is three levels up.
    return Path(__file__).resolve().parents[3]


REPO_ROOT = _find_repo_root()

LOCAL_HOSTS = frozenset({"localhost", "127.0.0.1", "::1", "postgres", "host.docker.internal"})


class AppEnv(StrEnum):
    DEVELOPMENT = "development"
    TEST = "test"
    STAGING = "staging"
    PRODUCTION = "production"


class DatabaseMode(StrEnum):
    LOCAL = "local"
    SUPABASE = "supabase"


class StorageProviderName(StrEnum):
    LOCAL = "local"
    SUPABASE = "supabase"


class ConfigurationError(RuntimeError):
    """Raised when the configuration is unsafe or incomplete. The API refuses to start."""


def _host_of(url: str) -> str:
    # SQLAlchemy URLs ("postgresql+psycopg://") parse fine with urlsplit.
    return (urlsplit(url).hostname or "").lower()


def is_local_host(host: str) -> bool:
    return host.lower() in LOCAL_HOSTS


class Settings(BaseSettings):
    model_config = SettingsConfigDict(
        env_file=REPO_ROOT / ".env",
        env_file_encoding="utf-8",
        extra="ignore",
        case_sensitive=False,
    )

    app_env: AppEnv = AppEnv.DEVELOPMENT
    log_level: str = "INFO"

    # Database
    database_mode: DatabaseMode | None = None
    postgres_port: int = 5432
    local_database_host: str = "localhost"
    local_database_port: int | None = None  # defaults to POSTGRES_PORT
    local_database_name: str = "kafium_dev"
    postgres_superuser_password: SecretStr | None = None
    kafium_owner_password: SecretStr | None = None
    kafium_app_password: SecretStr | None = None
    supabase_database_url: SecretStr | None = None
    supabase_migration_database_url: SecretStr | None = None
    allow_remote_db_in_dev: bool = False

    # Storage
    storage_provider: StorageProviderName | None = None
    local_storage_path: str = "./data/storage"
    storage_signing_key: SecretStr | None = None
    supabase_url: str | None = None
    supabase_secret_key: SecretStr | None = None

    # Email
    email_provider: str = "smtp"
    mailpit_smtp_port: int = 1025
    mailpit_ui_port: int = 8025
    smtp_host: str = "localhost"
    smtp_port: int | None = None  # defaults to MAILPIT_SMTP_PORT
    smtp_username: str | None = None
    smtp_password: SecretStr | None = None
    smtp_use_tls: bool = False
    email_from: str = "Kafium <no-reply@kafium.local>"

    # Apps
    api_port: int = 8000
    api_public_url: str = "http://localhost:8000"
    app_url: str = "http://localhost:3000"
    allowed_origins: str = "http://localhost:3000"
    migrations_dir: Path = Field(default_factory=lambda: REPO_ROOT / "supabase" / "migrations")

    # Kafium Identity (docs/AUTHENTICATION.md)
    auth_signing_key: SecretStr | None = None
    auth_signing_key_previous: SecretStr | None = None  # accepted while rotating keys
    auth_access_token_minutes: int = Field(default=15, ge=1, le=60)
    argon2_time_cost: int = Field(default=3, ge=1)
    argon2_memory_kib: int = Field(default=65536, ge=8192)
    argon2_parallelism: int = Field(default=1, ge=1)
    # Session lifetimes (Q-7): idle timeout and absolute maximum, in minutes.
    staff_session_idle_minutes: int = 12 * 60
    staff_session_max_minutes: int = 14 * 24 * 60
    platform_session_idle_minutes: int = 30
    platform_session_max_minutes: int = 8 * 60

    # ------------------------------------------------------------------ rules

    @model_validator(mode="after")
    def _apply_safety_rules(self) -> Settings:
        is_dev_like = self.app_env in (AppEnv.DEVELOPMENT, AppEnv.TEST)

        if self.database_mode is None:
            if not is_dev_like:
                raise ConfigurationError(
                    f"DATABASE_MODE must be set explicitly when APP_ENV={self.app_env}."
                )
            self.database_mode = DatabaseMode.LOCAL

        if self.storage_provider is None:
            if not is_dev_like:
                raise ConfigurationError(
                    f"STORAGE_PROVIDER must be set explicitly when APP_ENV={self.app_env}."
                )
            self.storage_provider = StorageProviderName.LOCAL

        if self.app_env == AppEnv.PRODUCTION:
            if self.database_mode == DatabaseMode.LOCAL:
                raise ConfigurationError("DATABASE_MODE=local is not allowed in production.")
            if self.storage_provider == StorageProviderName.LOCAL:
                raise ConfigurationError("STORAGE_PROVIDER=local is not allowed in production.")

        if self.database_mode == DatabaseMode.LOCAL:
            if self.kafium_app_password is None:
                raise ConfigurationError(
                    "KAFIUM_APP_PASSWORD is missing. Run scripts/setup.ps1 to create .env."
                )
            if not is_local_host(self.local_database_host) and not self.allow_remote_db_in_dev:
                raise ConfigurationError(
                    f"LOCAL_DATABASE_HOST={self.local_database_host!r} is not a local host. "
                    "Set ALLOW_REMOTE_DB_IN_DEV=true only if you really mean it."
                )
        else:
            if self.supabase_database_url is None:
                raise ConfigurationError("DATABASE_MODE=supabase requires SUPABASE_DATABASE_URL.")
            if is_dev_like and not self.allow_remote_db_in_dev:
                raise ConfigurationError(
                    "Refusing to use a Supabase (remote) database while APP_ENV="
                    f"{self.app_env}. Set ALLOW_REMOTE_DB_IN_DEV=true to override."
                )

        if (
            self.storage_signing_key is None
            or len(self.storage_signing_key.get_secret_value()) < 32
        ):
            if not is_dev_like:
                raise ConfigurationError("STORAGE_SIGNING_KEY must be at least 32 characters.")
            if self.storage_signing_key is None:
                raise ConfigurationError(
                    "STORAGE_SIGNING_KEY is missing. Run scripts/setup.ps1 to create .env."
                )

        if self.auth_signing_key is None:
            raise ConfigurationError(
                "AUTH_SIGNING_KEY is missing. Run scripts/setup.ps1 to add it to .env."
            )
        if len(self.auth_signing_key.get_secret_value()) < 32:
            raise ConfigurationError("AUTH_SIGNING_KEY must be at least 32 characters.")
        return self

    # --------------------------------------------------------------- derived

    @property
    def is_dev_like(self) -> bool:
        return self.app_env in (AppEnv.DEVELOPMENT, AppEnv.TEST)

    @property
    def effective_local_db_port(self) -> int:
        return self.local_database_port or self.postgres_port

    @property
    def effective_smtp_port(self) -> int:
        return self.smtp_port or self.mailpit_smtp_port

    def _local_url(self, user: str, password: SecretStr | None, database: str) -> str:
        pw = quote(password.get_secret_value(), safe="") if password else ""
        return (
            f"postgresql+psycopg://{user}:{pw}@{self.local_database_host}:"
            f"{self.effective_local_db_port}/{database}"
        )

    def app_database_url(self, database: str | None = None) -> str:
        """URL for the runtime role (kafium_app). This is the only URL the API uses."""
        if self.database_mode == DatabaseMode.LOCAL:
            return self._local_url(
                "kafium_app", self.kafium_app_password, database or self.local_database_name
            )
        assert self.supabase_database_url is not None
        return self.supabase_database_url.get_secret_value()

    def migration_database_url(self, database: str | None = None) -> str:
        """URL for the schema owner (kafium_owner). Used by the migration runner only."""
        if self.database_mode == DatabaseMode.LOCAL:
            if self.kafium_owner_password is None:
                raise ConfigurationError("KAFIUM_OWNER_PASSWORD is missing.")
            return self._local_url(
                "kafium_owner", self.kafium_owner_password, database or self.local_database_name
            )
        if self.supabase_migration_database_url is None:
            raise ConfigurationError("SUPABASE_MIGRATION_DATABASE_URL is missing.")
        return self.supabase_migration_database_url.get_secret_value()

    def admin_database_url(self, database: str = "postgres") -> str:
        """Superuser URL for the LOCAL container only (role bootstrap, reset)."""
        if self.database_mode != DatabaseMode.LOCAL or not self.is_dev_like:
            raise ConfigurationError("The admin connection exists only for the local database.")
        if self.postgres_superuser_password is None:
            raise ConfigurationError("POSTGRES_SUPERUSER_PASSWORD is missing.")
        return self._local_url("postgres", self.postgres_superuser_password, database)

    @property
    def database_host(self) -> str:
        return _host_of(self.app_database_url())

    @property
    def storage_root(self) -> Path:
        path = Path(self.local_storage_path)
        return path if path.is_absolute() else (REPO_ROOT / path).resolve()

    @property
    def secure_cookies(self) -> bool:
        """Secure cookies everywhere except plain-http local development and tests."""
        return not self.is_dev_like

    @property
    def trusted_origins(self) -> frozenset[str]:
        """Origins allowed to send state-changing requests (CSRF Origin check)."""
        origins = {o.rstrip("/") for o in self.allowed_origin_list}
        origins.add(self.app_url.rstrip("/"))
        return frozenset(origins)

    @property
    def allowed_origin_list(self) -> list[str]:
        return [o.strip() for o in self.allowed_origins.split(",") if o.strip()]


@lru_cache
def get_settings() -> Settings:
    return Settings()
