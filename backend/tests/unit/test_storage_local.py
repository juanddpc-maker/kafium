from __future__ import annotations

import time
from pathlib import Path
from urllib.parse import parse_qs, urlsplit

import pytest

from app.integrations.storage import StorageError, Visibility, validate_key
from app.integrations.storage.local import LocalStorageProvider

KEY = "tenants/0b6c7a8e-0000-4000-8000-000000000001/products/p1/photo.jpg"


@pytest.fixture
def storage(tmp_path: Path) -> LocalStorageProvider:
    return LocalStorageProvider(tmp_path, "http://localhost:8000", b"x" * 32)


def test_upload_download_exists_delete(storage: LocalStorageProvider) -> None:
    obj = storage.upload_file(KEY, b"data", "image/jpeg", Visibility.PUBLIC)
    assert obj.size == 4
    assert storage.file_exists(KEY, Visibility.PUBLIC)
    assert not storage.file_exists(KEY, Visibility.PRIVATE)
    assert storage.download_file(KEY, Visibility.PUBLIC) == b"data"
    assert storage.delete_file(KEY, Visibility.PUBLIC) is True
    assert storage.delete_file(KEY, Visibility.PUBLIC) is False
    with pytest.raises(StorageError):
        storage.download_file(KEY, Visibility.PUBLIC)


def test_public_and_private_trees_are_separate(
    storage: LocalStorageProvider, tmp_path: Path
) -> None:
    storage.upload_file(KEY, b"secret", "image/jpeg", Visibility.PRIVATE)
    assert (tmp_path / "private" / KEY).is_file()
    assert not (tmp_path / "public" / KEY).exists()


def test_public_url(storage: LocalStorageProvider) -> None:
    assert storage.get_public_url(KEY) == f"http://localhost:8000/media/public/{KEY}"


def test_signed_url_roundtrip_and_tampering(storage: LocalStorageProvider) -> None:
    url = storage.create_signed_url(KEY, expires_in_seconds=60)
    parts = urlsplit(url)
    assert parts.path == f"/media/private/{KEY}"
    q = parse_qs(parts.query)
    exp, sig = int(q["exp"][0]), q["sig"][0]
    assert storage.verify_signature(KEY, exp, sig)
    assert not storage.verify_signature(KEY, exp + 1, sig)  # extended expiry
    assert not storage.verify_signature(KEY.replace("p1", "p2"), exp, sig)  # other file
    assert not storage.verify_signature(KEY, exp, "0" * 64)
    assert not storage.verify_signature(KEY, exp, sig, now=time.time() + 120)  # expired


def test_signed_url_lifetime_is_bounded(storage: LocalStorageProvider) -> None:
    with pytest.raises(StorageError):
        storage.create_signed_url(KEY, expires_in_seconds=86_400)


@pytest.mark.parametrize(
    "key",
    ["", "/etc/passwd", "../x", "a/../../x", "a/./b", "a\\b", "a//b", "a/.hidden", "a/b..c"],
)
def test_bad_keys_are_rejected(key: str) -> None:
    with pytest.raises(StorageError):
        validate_key(key)
