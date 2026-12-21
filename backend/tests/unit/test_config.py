from __future__ import annotations

import pytest

from app.core.config import ConfigurationError, DatabaseMode, Settings

KEY = "k" * 40


@pytest.fixture(autouse=True)
def _clean_env(monkeypatch: pytest.MonkeyPatch) -> None:
    for name in Settings.model_fields:
        monkeypatch.delenv(name.upper(), raising=False)


def make(**kwargs) -> Settings:
    base = {"kafium_app_password": "pw", "storage_signing_key": KEY}
    return Settings(_env_file=None, **{**base, **kwargs})


def test_development_without_supabase_uses_local_database() -> None:
    s = make(app_env="development")
    assert s.database_mode == DatabaseMode.LOCAL
    assert s.app_database_url().startswith("postgresql+psycopg://kafium_app:")
    assert "@localhost:5432/kafium_dev" in s.app_database_url()


def test_production_requires_explicit_database_mode() -> None:
    with pytest.raises(ConfigurationError, match="DATABASE_MODE must be set"):
        make(app_env="production", storage_provider="supabase")


def test_production_refuses_local_database() -> None:
    with pytest.raises(ConfigurationError, match="not allowed in production"):
        make(app_env="production", database_mode="local", storage_provider="supabase")


def test_production_refuses_local_storage() -> None:
    with pytest.raises(ConfigurationError, match="STORAGE_PROVIDER=local"):
        make(
            app_env="production",
            database_mode="supabase",
            supabase_database_url="postgresql://u:p@db.example.com/postgres",
            storage_provider="local",
        )


def test_production_supabase_mode_without_url_fails_instead_of_falling_back() -> None:
    with pytest.raises(ConfigurationError, match="requires SUPABASE_DATABASE_URL"):
        make(app_env="production", database_mode="supabase", storage_provider="supabase")


def test_production_with_supabase_never_points_at_local() -> None:
    url = "postgresql+psycopg://kafium_app:p@pooler.example.com:6543/postgres"
    s = make(
        app_env="production",
        database_mode="supabase",
        supabase_database_url=url,
        storage_provider="supabase",
    )
    assert s.app_database_url() == url


def test_development_refuses_remote_local_host_without_flag() -> None:
    with pytest.raises(ConfigurationError, match="not a local host"):
        make(local_database_host="db.prod.example.com")
    s = make(local_database_host="db.prod.example.com", allow_remote_db_in_dev=True)
    assert s.database_host == "db.prod.example.com"


def test_development_refuses_supabase_without_flag() -> None:
    with pytest.raises(ConfigurationError, match="ALLOW_REMOTE_DB_IN_DEV"):
        make(database_mode="supabase", supabase_database_url="postgresql://u:p@h/db")


def test_missing_app_password_is_a_clear_error() -> None:
    with pytest.raises(ConfigurationError, match="KAFIUM_APP_PASSWORD"):
        Settings(_env_file=None, storage_signing_key=KEY)


def test_admin_url_only_for_local_dev() -> None:
    s = make(
        app_env="staging",
        database_mode="supabase",
        supabase_database_url="postgresql://u:p@h/db",
        storage_provider="supabase",
    )
    with pytest.raises(ConfigurationError):
        s.admin_database_url()


def test_passwords_with_special_characters_are_url_encoded() -> None:
    s = make(kafium_app_password="p@ss:/word")
    assert "p%40ss%3A%2Fword@" in s.app_database_url()


def test_ports_are_configurable() -> None:
    s = make(postgres_port=55432, mailpit_smtp_port=2025)
    assert ":55432/" in s.app_database_url()
    assert s.effective_smtp_port == 2025
