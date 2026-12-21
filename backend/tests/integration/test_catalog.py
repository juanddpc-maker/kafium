"""Catalog CRUD through the API: permissions, isolation, versions, public menu."""

from __future__ import annotations

from collections.abc import Iterator

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import Engine

from app.main import create_app

ORIGIN = {"Origin": "http://localhost:3000"}
CASA = "/api/v1/t/casacafe"
ORIGEN = "/api/v1/t/cafeorigen"


@pytest.fixture
def client(app_engine: Engine) -> Iterator[TestClient]:
    with TestClient(create_app()) as c:
        yield c


def sign_in(c: TestClient, prefix: str, username: str, password: str) -> dict[str, str]:
    r = c.post(
        f"{prefix}/auth/login", json={"username": username, "password": password}, headers=ORIGIN
    )
    assert r.status_code == 200, r.text
    return {**ORIGIN, "X-CSRF-Token": c.cookies.get("kf_csrf", path="/") or ""}


def casa_admin(c: TestClient) -> dict[str, str]:
    return sign_in(c, CASA, "admin", "CasaCafe-Demo-2026")


def test_full_category_and_product_lifecycle(client: TestClient) -> None:
    h = casa_admin(client)
    r = client.post(f"{CASA}/catalog/categories", json={"name": {"es-MX": "Tés"}}, headers=h)
    assert r.status_code == 201, r.text
    cat_id = r.json()["id"]

    r = client.post(
        f"{CASA}/catalog/products",
        json={
            "category_id": cat_id,
            "name": {"es-MX": "Té chai", "en-US": "Chai tea"},
            "price_minor": 5850,
            "is_loyalty_eligible": True,
        },
        headers=h,
    )
    assert r.status_code == 201, r.text
    prod_id = r.json()["id"]

    catalog = client.get(f"{CASA}/catalog").json()
    cat = next(c for c in catalog["categories"] if c["id"] == cat_id)
    prod = cat["products"][0]
    assert prod["name"] == {"es-MX": "Té chai", "en-US": "Chai tea"}
    assert prod["price_minor"] == 5850 and prod["version"] == 1

    # Edit with the right version, then a stale edit is refused.
    r = client.patch(
        f"{CASA}/catalog/products/{prod_id}", json={"version": 1, "price_minor": 6000}, headers=h
    )
    assert r.status_code == 204, r.text
    r = client.patch(
        f"{CASA}/catalog/products/{prod_id}", json={"version": 1, "price_minor": 1}, headers=h
    )
    assert r.status_code == 409 and r.json()["code"] == "catalog.version_conflict"

    menu = client.get(f"{CASA}/public/menu").json()
    names = [p["name"]["es-MX"] for c in menu["categories"] for p in c["products"]]
    assert "Té chai" in names
    assert menu["currency"] == "MXN"

    # Inactive products disappear from the public menu but stay in the staff catalog.
    r = client.patch(
        f"{CASA}/catalog/products/{prod_id}", json={"version": 2, "is_active": False}, headers=h
    )
    assert r.status_code == 204
    menu = client.get(f"{CASA}/public/menu").json()
    assert "Té chai" not in [p["name"]["es-MX"] for c in menu["categories"] for p in c["products"]]

    # A category with products can't be archived; archive the product first.
    r = client.post(f"{CASA}/catalog/categories/{cat_id}/archive", headers=h)
    assert r.status_code == 409 and r.json()["code"] == "catalog.category_not_empty"
    assert client.post(f"{CASA}/catalog/products/{prod_id}/archive", headers=h).status_code == 204
    assert client.post(f"{CASA}/catalog/categories/{cat_id}/archive", headers=h).status_code == 204
    ids = [c["id"] for c in client.get(f"{CASA}/catalog").json()["categories"]]
    assert cat_id not in ids


def test_public_menu_shows_each_cafeteria_its_own_products(client: TestClient) -> None:
    casa = client.get(f"{CASA}/public/menu").json()
    origen = client.get(f"{ORIGEN}/public/menu").json()
    casa_names = {p["name"]["es-MX"] for c in casa["categories"] for p in c["products"]}
    origen_names = {p["name"]["es-MX"] for c in origen["categories"] for p in c["products"]}
    assert "Americano" in casa_names and "Americano" not in origen_names
    assert "Pour over Chiapas" in origen_names and "Pour over Chiapas" not in casa_names


def test_cashier_can_read_but_not_write(client: TestClient) -> None:
    h = sign_in(client, CASA, "cajero", "Cajero-Demo-2026")
    assert client.get(f"{CASA}/catalog").status_code == 200
    r = client.post(f"{CASA}/catalog/categories", json={"name": {"es-MX": "X"}}, headers=h)
    assert r.status_code == 403 and r.json()["code"] == "auth.forbidden"


def test_writes_need_csrf(client: TestClient) -> None:
    casa_admin(client)
    r = client.post(f"{CASA}/catalog/categories", json={"name": {"es-MX": "X"}}, headers=ORIGIN)
    assert r.status_code == 403


def test_cannot_touch_another_cafeterias_items(client: TestClient) -> None:
    h_origen = sign_in(client, ORIGEN, "admin", "CafeOrigen-Demo-2026")
    origen_cat = client.get(f"{ORIGEN}/catalog").json()["categories"][0]
    origen_prod = origen_cat["products"][0]

    with TestClient(create_app()) as other:
        h = casa_admin(other)
        # Casa Café's admin addresses Café Origen's rows through Casa Café's API: not found.
        r = other.patch(
            f"{CASA}/catalog/products/{origen_prod['id']}",
            json={"version": origen_prod["version"], "price_minor": 1},
            headers=h,
        )
        assert r.status_code == 404
        r = other.post(
            f"{CASA}/catalog/products",
            json={"category_id": origen_cat["id"], "name": {"es-MX": "Intruso"}, "price_minor": 1},
            headers=h,
        )
        assert r.status_code == 422 and r.json()["code"] == "catalog.category_invalid"
        assert (
            other.post(
                f"{CASA}/catalog/products/{origen_prod['id']}/archive", headers=h
            ).status_code
            == 404
        )
    # Untouched on Café Origen's side.
    again = client.get(f"{ORIGEN}/catalog").json()["categories"][0]["products"][0]
    assert again["version"] == origen_prod["version"]
    assert h_origen


@pytest.mark.parametrize(
    "body",
    [
        {"name": {"es-MX": "Sin precio"}},
        {"name": {"es-MX": "Negativo"}, "price_minor": -1},
        {"name": {"es-MX": "Flotante"}, "price_minor": 45.5},
        {"name": {"en-US": "No Spanish"}, "price_minor": 100},
        {"name": {"es-MX": "  "}, "price_minor": 100},
    ],
)
def test_product_validation(client: TestClient, body: dict) -> None:
    h = casa_admin(client)
    cat_id = client.get(f"{CASA}/catalog").json()["categories"][0]["id"]
    r = client.post(f"{CASA}/catalog/products", json={"category_id": cat_id, **body}, headers=h)
    assert r.status_code == 422, r.text


def test_duplicate_sku_is_a_clear_conflict(client: TestClient) -> None:
    h = casa_admin(client)
    cat_id = client.get(f"{CASA}/catalog").json()["categories"][0]["id"]
    body = {"category_id": cat_id, "name": {"es-MX": "Con SKU"}, "price_minor": 100, "sku": "DUP-1"}
    first = client.post(f"{CASA}/catalog/products", json=body, headers=h)
    assert first.status_code == 201
    second = client.post(f"{CASA}/catalog/products", json=body, headers=h)
    assert second.status_code == 409 and second.json()["code"] == "catalog.sku_taken"
    client.post(f"{CASA}/catalog/products/{first.json()['id']}/archive", headers=h)
