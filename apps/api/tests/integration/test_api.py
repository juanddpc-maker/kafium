"""API against the real test database (and local storage)."""

from __future__ import annotations

import time
import uuid
from urllib.parse import urlsplit

import pytest
from fastapi.testclient import TestClient

from app.integrations.storage import Visibility, get_storage
from app.main import create_app


@pytest.fixture(scope="module")
def client(app_engine) -> TestClient:
    with TestClient(create_app()) as c:
        yield c


def test_ready_reports_database_and_migrations(client: TestClient) -> None:
    r = client.get("/ready")
    assert r.status_code == 200, r.text
    body = r.json()
    assert body["checks"]["database"] == "ok"
    assert body["checks"]["migrations"]["pending"] == []


def test_ready_answers_head(client: TestClient) -> None:
    assert client.head("/ready").status_code == 200


def test_public_profiles_are_isolated(client: TestClient) -> None:
    casa = client.get("/api/v1/t/casacafe/public/profile").json()
    origen = client.get("/api/v1/t/cafeorigen/public/profile").json()
    assert casa["commercial_name"] == "Casa Café"
    assert {b["code"] for b in casa["branches"]} == {"centro", "otay"}
    assert casa["branding"]["color_primary"] == "#29221D"
    assert origen["commercial_name"] == "Café Origen"
    assert {b["code"] for b in origen["branches"]} == {"principal"}
    assert casa["settings"]["currency"] == "MXN" and casa["settings"]["default_locale"] == "es-MX"


def test_slug_is_case_insensitive_and_unknown_is_404(client: TestClient) -> None:
    assert client.get("/api/v1/t/CasaCafe/public/profile").status_code == 200
    r = client.get("/api/v1/t/doesnotexist/public/profile")
    assert r.status_code == 404
    assert r.json()["code"] == "tenant.not_found"


def test_private_files_need_a_valid_signature(client: TestClient) -> None:
    storage = get_storage()
    key = f"tenants/{uuid.uuid4()}/receipts/r1/receipt.txt"
    storage.upload_file(key, b"private receipt", "text/plain", Visibility.PRIVATE)
    try:
        signed = urlsplit(storage.create_signed_url(key, 60))
        ok = client.get(f"{signed.path}?{signed.query}")
        assert ok.status_code == 200 and ok.content == b"private receipt"
        assert ok.headers["cache-control"] == "private, no-store"

        assert client.get(signed.path).status_code == 422  # no signature at all
        tampered = signed.query.replace("sig=", "sig=0")[: len(signed.query)]
        assert client.get(f"{signed.path}?{tampered}").status_code == 404
        exp = int(time.time()) - 1
        assert client.get(f"{signed.path}?exp={exp}&sig={'0' * 64}").status_code == 404
        # The private tree is never reachable through the public route.
        assert client.get(f"/media/public/{key}").status_code == 404
    finally:
        storage.delete_file(key, Visibility.PRIVATE)


def test_public_files_are_served(client: TestClient) -> None:
    storage = get_storage()
    key = f"tenants/{uuid.uuid4()}/logos/logo.txt"
    storage.upload_file(key, b"logo", "text/plain", Visibility.PUBLIC)
    try:
        r = client.get(urlsplit(storage.get_public_url(key)).path)
        assert r.status_code == 200 and r.content == b"logo"
    finally:
        storage.delete_file(key, Visibility.PUBLIC)


def test_path_traversal_is_rejected(client: TestClient) -> None:
    assert client.get("/media/public/../../.env").status_code == 404
    assert client.get("/media/public/%2e%2e/%2e%2e/.env").status_code == 404
