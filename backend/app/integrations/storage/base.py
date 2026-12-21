"""Storage port. Business modules depend on this, never on a provider.

Keys look like ``tenants/{tenant_id}/{area}/{entity_id}/{file}.{ext}``. The
tenant id in a key always comes from the resolved request context, never
from the client.

Two visibilities mirror the two production buckets:
* PUBLIC  - menu images, logos, banners. Served directly.
* PRIVATE - avatars, receipts, exports. Only through short-lived signed URLs
  issued by the API after a permission check.
"""

from __future__ import annotations

import re
from dataclasses import dataclass
from enum import StrEnum
from typing import Protocol


class Visibility(StrEnum):
    PUBLIC = "public"
    PRIVATE = "private"


class StorageError(RuntimeError):
    pass


@dataclass(frozen=True, slots=True)
class StoredObject:
    key: str
    visibility: Visibility
    size: int
    content_type: str


_SEGMENT = re.compile(r"^[A-Za-z0-9][A-Za-z0-9._-]{0,127}$")
MAX_KEY_LENGTH = 512


def validate_key(key: str) -> str:
    """Reject anything that could escape the storage root or confuse a bucket."""
    if not key or len(key) > MAX_KEY_LENGTH or key.startswith("/") or "\\" in key:
        raise StorageError(f"invalid storage key: {key!r}")
    for segment in key.split("/"):
        if not _SEGMENT.match(segment) or segment in {".", ".."} or ".." in segment:
            raise StorageError(f"invalid storage key segment: {segment!r}")
    return key


class StoragePort(Protocol):
    def upload_file(
        self, key: str, data: bytes, content_type: str, visibility: Visibility
    ) -> StoredObject: ...

    def download_file(self, key: str, visibility: Visibility) -> bytes: ...

    def delete_file(self, key: str, visibility: Visibility) -> bool: ...

    def file_exists(self, key: str, visibility: Visibility) -> bool: ...

    def get_public_url(self, key: str) -> str: ...

    def create_signed_url(self, key: str, expires_in_seconds: int = 300) -> str: ...
