"""Local filesystem storage for development.

Layout: ``{root}/public/{key}`` and ``{root}/private/{key}``. Only the public
tree is served directly (``/media/public/...``). Private files are served by
``/media/private/...`` only with a valid, unexpired HMAC signature, so running
locally never makes them public.
"""

from __future__ import annotations

import hashlib
import hmac
import time
from pathlib import Path
from urllib.parse import quote, urlencode

from app.integrations.storage.base import StorageError, StoredObject, Visibility, validate_key

MAX_SIGNED_URL_SECONDS = 3600


class LocalStorageProvider:
    def __init__(self, root: Path, public_base_url: str, signing_key: bytes) -> None:
        if len(signing_key) < 16:
            raise StorageError("signing key too short")
        self.root = root.resolve()
        self.public_base_url = public_base_url.rstrip("/")
        self._signing_key = signing_key
        for vis in Visibility:
            (self.root / vis.value).mkdir(parents=True, exist_ok=True)

    # ---------------------------------------------------------------- paths
    def path_for(self, key: str, visibility: Visibility) -> Path:
        validate_key(key)
        base = (self.root / visibility.value).resolve()
        path = (base / key).resolve()
        if not path.is_relative_to(base):
            raise StorageError("key escapes the storage root")
        return path

    # ----------------------------------------------------------- operations
    def upload_file(
        self, key: str, data: bytes, content_type: str, visibility: Visibility
    ) -> StoredObject:
        path = self.path_for(key, visibility)
        path.parent.mkdir(parents=True, exist_ok=True)
        tmp = path.with_name(path.name + ".tmp")
        tmp.write_bytes(data)
        tmp.replace(path)
        return StoredObject(key, visibility, len(data), content_type)

    def download_file(self, key: str, visibility: Visibility) -> bytes:
        path = self.path_for(key, visibility)
        if not path.is_file():
            raise StorageError(f"not found: {key}")
        return path.read_bytes()

    def delete_file(self, key: str, visibility: Visibility) -> bool:
        path = self.path_for(key, visibility)
        if path.is_file():
            path.unlink()
            return True
        return False

    def file_exists(self, key: str, visibility: Visibility) -> bool:
        return self.path_for(key, visibility).is_file()

    def get_public_url(self, key: str) -> str:
        validate_key(key)
        return f"{self.public_base_url}/media/public/{quote(key)}"

    # -------------------------------------------------------- signed access
    def _signature(self, key: str, expires: int) -> str:
        msg = f"{key}\n{expires}".encode()
        return hmac.new(self._signing_key, msg, hashlib.sha256).hexdigest()

    def create_signed_url(self, key: str, expires_in_seconds: int = 300) -> str:
        validate_key(key)
        if not 1 <= expires_in_seconds <= MAX_SIGNED_URL_SECONDS:
            raise StorageError("signed URL lifetime must be 1..3600 seconds")
        expires = int(time.time()) + expires_in_seconds
        query = urlencode({"exp": expires, "sig": self._signature(key, expires)})
        return f"{self.public_base_url}/media/private/{quote(key)}?{query}"

    def verify_signature(
        self, key: str, expires: int, signature: str, now: float | None = None
    ) -> bool:
        if (now if now is not None else time.time()) > expires:
            return False
        return hmac.compare_digest(self._signature(key, expires), signature)
