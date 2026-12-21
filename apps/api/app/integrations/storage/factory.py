from __future__ import annotations

from functools import lru_cache

from app.core.config import StorageProviderName, get_settings
from app.integrations.storage.base import StoragePort


@lru_cache
def get_storage() -> StoragePort:
    settings = get_settings()
    if settings.storage_provider == StorageProviderName.LOCAL:
        from app.integrations.storage.local import LocalStorageProvider

        assert settings.storage_signing_key is not None
        return LocalStorageProvider(
            settings.storage_root,
            settings.api_public_url,
            settings.storage_signing_key.get_secret_value().encode(),
        )
    from app.integrations.storage.supabase import SupabaseStorageProvider

    return SupabaseStorageProvider(
        settings.supabase_url or "",
        settings.supabase_secret_key.get_secret_value() if settings.supabase_secret_key else "",
    )
