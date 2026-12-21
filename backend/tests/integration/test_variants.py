"""Sizes with their own price per product: editing, menu, sale and isolation."""

from __future__ import annotations

import uuid
from collections.abc import Iterator

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import Engine

from app.main import create_app
from tests.integration.test_modifiers import CASA, ORIGEN, menu_product, sell, sign_in


@pytest.fixture
def client(app_engine: Engine) -> Iterator[TestClient]:
    with TestClient(create_app()) as c:
        yield c


def new_product(c: TestClient, h: dict, name: str) -> str:
    cats = c.get(f"{CASA}/catalog").json()["categories"]
    r = c.post(
        f"{CASA}/catalog/products",
        json={"category_id": cats[0]["id"], "name": {"es-MX": name}, "price_minor": 5000},
        headers=h,
    )
    assert r.status_code == 201, r.text
    return r.json()["id"]


def sizes(c: TestClient, pid: str) -> list[dict]:
    cats = c.get(f"{CASA}/catalog").json()["categories"]
    return next(p for cat in cats for p in cat["products"] if p["id"] == pid)["variants"]


def test_owner_sets_sizes_and_the_sale_uses_them(client: TestClient) -> None:
    h = sign_in(client, CASA, "admin", "CasaCafe-Demo-2026")
    name = f"Moka prueba {uuid.uuid4().hex[:6]}"
    pid = new_product(client, h, name)
    body = {
        "variants": [
            {"name": {"es-MX": "12 oz"}, "price_minor": 7500},
            {"name": {"es-MX": "16 oz"}, "price_minor": 8000, "is_default": True},
        ]
    }
    r = client.put(f"{CASA}/catalog/products/{pid}/variants", json=body, headers=h)
    assert r.status_code == 204, r.text
    got = sizes(client, pid)
    assert [(v["name"]["es-MX"], v["price_minor"], v["is_default"]) for v in got] == [
        ("12 oz", 7500, False),
        ("16 oz", 8000, True),
    ]
    menu = menu_product(client, CASA, name)
    assert [v["price_minor"] for v in menu["variants"]] == [7500, 8000]

    # No size chosen: the default one (16 oz).
    r = sell(client, h, [{"product_id": pid, "quantity": 1}])
    assert r.status_code == 201, r.text
    assert r.json()["items"][0]["unit_price_minor"] == 8000
    old_12 = got[0]["id"]

    # Change a price, drop the 12 oz: the old id is refused, past orders keep it.
    body = {"variants": [{"id": got[1]["id"], "name": {"es-MX": "16 oz"}, "price_minor": 8200}]}
    assert (
        client.put(f"{CASA}/catalog/products/{pid}/variants", json=body, headers=h).status_code
        == 204
    )
    assert [v["price_minor"] for v in sizes(client, pid)] == [8200]
    r = sell(client, h, [{"product_id": pid, "quantity": 1, "variant_id": old_12}])
    assert r.json()["code"] == "orders.variant_invalid"

    # Empty list: sold as itself again, at its base price.
    r = client.put(f"{CASA}/catalog/products/{pid}/variants", json={"variants": []}, headers=h)
    assert r.status_code == 204
    r = sell(client, h, [{"product_id": pid, "quantity": 1}])
    assert r.json()["items"][0]["unit_price_minor"] == 5000
    assert r.json()["items"][0]["variant"] is None


def test_bad_size_lists_are_refused(client: TestClient) -> None:
    h = sign_in(client, CASA, "admin", "CasaCafe-Demo-2026")
    pid = new_product(client, h, f"Inválido {uuid.uuid4().hex[:6]}")
    url = f"{CASA}/catalog/products/{pid}/variants"
    dup = {"variants": [{"name": {"es-MX": "12 oz"}, "price_minor": 1}] * 2}
    assert client.put(url, json=dup, headers=h).status_code == 422
    two_defaults = {
        "variants": [
            {"name": {"es-MX": "A"}, "price_minor": 1, "is_default": True},
            {"name": {"es-MX": "B"}, "price_minor": 1, "is_default": True},
        ]
    }
    assert client.put(url, json=two_defaults, headers=h).status_code == 422
    # Another product's size id can't be reused here.
    latte = menu_product(client, CASA, "Latte")
    steal = {
        "variants": [
            {"id": latte["variants"][0]["id"], "name": {"es-MX": "12 oz"}, "price_minor": 1}
        ]
    }
    r = client.put(url, json=steal, headers=h)
    assert r.status_code == 422 and r.json()["code"] == "catalog.variant_invalid"


def test_sizes_need_catalog_write_and_stay_in_their_cafeteria(client: TestClient) -> None:
    latte = menu_product(client, CASA, "Latte")
    body = {"variants": [{"name": {"es-MX": "Gigante"}, "price_minor": 1}]}
    sign_in(client, CASA, "cajero", "Cajero-Demo-2026")
    h = sign_in(client, CASA, "cajero", "Cajero-Demo-2026")
    r = client.put(f"{CASA}/catalog/products/{latte['id']}/variants", json=body, headers=h)
    assert r.status_code == 403
    h = sign_in(client, ORIGEN, "admin", "CafeOrigen-Demo-2026")
    r = client.put(f"{ORIGEN}/catalog/products/{latte['id']}/variants", json=body, headers=h)
    assert r.status_code == 404
    assert [v["name"]["es-MX"] for v in menu_product(client, CASA, "Latte")["variants"]] == [
        "12 oz",
        "16 oz",
    ]


def test_a_group_is_assigned_to_many_drinks_at_once(client: TestClient) -> None:
    h = sign_in(client, CASA, "admin", "CasaCafe-Demo-2026")
    r = client.post(
        f"{CASA}/catalog/modifier-groups",
        json={
            "name": {"es-MX": f"Toppings {uuid.uuid4().hex[:4]}"},
            "selection": "MULTIPLE",
            "max_select": 2,
        },
        headers=h,
    )
    gid = r.json()["id"]
    client.post(
        f"{CASA}/catalog/modifier-groups/{gid}/options",
        json={"name": {"es-MX": "Cold foam"}, "price_delta_minor": 1500},
        headers=h,
    )
    latte = menu_product(client, CASA, "Latte")
    americano = menu_product(client, CASA, "Americano")
    url = f"{CASA}/catalog/modifier-groups/{gid}/products"
    r = client.put(url, json={"product_ids": [latte["id"], americano["id"]]}, headers=h)
    assert r.status_code == 204, r.text
    latte = menu_product(client, CASA, "Latte")
    # Its other groups stay, and the new one goes last.
    assert [g["name"]["es-MX"] for g in latte["modifier_groups"]][:2] == ["Leche", "Extras"]
    assert latte["modifier_groups"][-1]["id"] == gid
    assert menu_product(client, CASA, "Americano")["modifier_groups"][-1]["id"] == gid

    # Only the Americano now; the Latte loses it, keeps the rest.
    assert client.put(url, json={"product_ids": [americano["id"]]}, headers=h).status_code == 204
    assert gid not in [g["id"] for g in menu_product(client, CASA, "Latte")["modifier_groups"]]
    assert gid in [g["id"] for g in menu_product(client, CASA, "Americano")["modifier_groups"]]
    assert client.put(url, json={"product_ids": []}, headers=h).status_code == 204

    r = client.put(url, json={"product_ids": ["nope"]}, headers=h)
    assert r.json()["code"] == "catalog.product_invalid"
    # Another cafeteria's product or group: refused.
    origen = sign_in(client, ORIGEN, "admin", "CafeOrigen-Demo-2026")
    r = client.put(
        f"{ORIGEN}/catalog/modifier-groups/{gid}/products", json={"product_ids": []}, headers=origen
    )
    assert r.status_code == 404
    h = sign_in(client, CASA, "cajero", "Cajero-Demo-2026")
    assert client.put(url, json={"product_ids": []}, headers=h).status_code == 403
