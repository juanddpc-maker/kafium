"""Supabase Storage provider (production). Backend-only, uses the secret key.

Not exercised locally: there are no cloud credentials in Phase 1. It must be
tested against a staging project before the first deployment.
"""

from __future__ import annotations

from urllib.parse import quote

import httpx

from app.integrations.storage.base import StorageError, StoredObject, Visibility, validate_key

BUCKETS = {Visibility.PUBLIC: "kafium-public", Visibility.PRIVATE: "kafium-private"}


class SupabaseStorageProvider:
    def __init__(self, project_url: str, secret_key: str, timeout: float = 15.0) -> None:
        if not project_url or not secret_key:
            raise StorageError("SUPABASE_URL and SUPABASE_SECRET_KEY are required")
        self.base = project_url.rstrip("/") + "/storage/v1"
        self._client = httpx.Client(
            timeout=timeout,
            headers={"Authorization": f"Bearer {secret_key}", "apikey": secret_key},
        )

    def _obj(self, visibility: Visibility, key: str) -> str:
        return f"{BUCKETS[visibility]}/{quote(validate_key(key))}"

    def upload_file(
        self, key: str, data: bytes, content_type: str, visibility: Visibility
    ) -> StoredObject:
        r = self._client.post(
            f"{self.base}/object/{self._obj(visibility, key)}",
            content=data,
            headers={"Content-Type": content_type, "x-upsert": "true"},
        )
        if r.status_code >= 400:
            raise StorageError(f"upload failed with HTTP {r.status_code}")
        return StoredObject(key, visibility, len(data), content_type)

    def download_file(self, key: str, visibility: Visibility) -> bytes:
        r = self._client.get(f"{self.base}/object/authenticated/{self._obj(visibility, key)}")
        if r.status_code >= 400:
            raise StorageError(f"download failed with HTTP {r.status_code}")
        return r.content

    def delete_file(self, key: str, visibility: Visibility) -> bool:
        r = self._client.request(
            "DELETE",
            f"{self.base}/object/{BUCKETS[visibility]}",
            json={"prefixes": [validate_key(key)]},
        )
        if r.status_code >= 400:
            raise StorageError(f"delete failed with HTTP {r.status_code}")
        return bool(r.json())

    def file_exists(self, key: str, visibility: Visibility) -> bool:
        r = self._client.get(f"{self.base}/object/info/{self._obj(visibility, key)}")
        return r.status_code == 200

    def get_public_url(self, key: str) -> str:
        return f"{self.base}/object/public/{self._obj(Visibility.PUBLIC, key)}"

    def create_signed_url(self, key: str, expires_in_seconds: int = 300) -> str:
        r = self._client.post(
            f"{self.base}/object/sign/{self._obj(Visibility.PRIVATE, key)}",
            json={"expiresIn": expires_in_seconds},
        )
        if r.status_code >= 400:
            raise StorageError(f"signing failed with HTTP {r.status_code}")
        return self.base + r.json()["signedURL"]
