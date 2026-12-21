"""Serves locally stored files (LocalStorageProvider only).

* /media/public/{key}  - public bucket mirror.
* /media/private/{key}?exp=&sig=  - only with a valid, unexpired signature.
  The API issues these URLs after its own permission check.
"""

from __future__ import annotations

import mimetypes
from typing import Annotated

from fastapi import APIRouter, Query
from fastapi.responses import FileResponse

from app.core.errors import ProblemError
from app.integrations.storage import StorageError, Visibility, get_storage
from app.integrations.storage.local import LocalStorageProvider

router = APIRouter(prefix="/media", tags=["media"], include_in_schema=False)

_NOT_FOUND = ProblemError(404, "file.not_found", "File not found")


def _local() -> LocalStorageProvider:
    storage = get_storage()
    if not isinstance(storage, LocalStorageProvider):
        raise _NOT_FOUND
    return storage


def _serve(storage: LocalStorageProvider, key: str, visibility: Visibility, cache: str):
    try:
        path = storage.path_for(key, visibility)
    except StorageError:
        raise _NOT_FOUND from None
    if not path.is_file():
        raise _NOT_FOUND
    media_type = mimetypes.guess_type(path.name)[0] or "application/octet-stream"
    return FileResponse(
        path,
        media_type=media_type,
        headers={"Cache-Control": cache, "X-Content-Type-Options": "nosniff"},
    )


@router.get("/public/{key:path}")
def public_file(key: str) -> FileResponse:
    return _serve(_local(), key, Visibility.PUBLIC, "public, max-age=300")


@router.get("/private/{key:path}")
def private_file(
    key: str,
    exp: Annotated[int, Query()],
    sig: Annotated[str, Query(min_length=64, max_length=64)],
) -> FileResponse:
    storage = _local()
    if not storage.verify_signature(key, exp, sig):
        # Same answer for "bad signature", "expired" and "missing": reveal nothing.
        raise _NOT_FOUND
    return _serve(storage, key, Visibility.PRIVATE, "private, no-store")
