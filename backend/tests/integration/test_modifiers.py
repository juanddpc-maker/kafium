"""Sizes and extras: catalog CRUD, menu, and server-side pricing at the POS."""

from __future__ import annotations

import uuid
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
    c.cookies.clear()
    r = c.post(
        f"{prefix}/auth/login", json={"username": username, "password": password}, headers=ORIGIN
    )
    assert r.status_code == 200, r.text
    return {**ORIGIN, "X-CSRF-Token": c.cookies.get("kf_csrf", path="/") or ""}


def key() -> dict[str, str]:
    return {"Idempotency-Key": str(uuid.uuid4())}


def menu_product(c: TestClient, prefix: str, name: str) -> dict:
    menu = c.get(f"{prefix}/public/menu").json()
    return next(
        p for cat in menu["categories"] for p in cat["products"] if p["name"]["es-MX"] == name
    )


def option(product: dict, group: str, name: str) -> str:
    g = next(g for g in product["modifier_groups"] if g["name"]["es-MX"] == group)
    return next(o["id"] for o in g["options"] if o["name"]["es-MX"] == name)


def sell(c: TestClient, h: dict, lines: list[dict], **extra: object):
    return c.post(
        f"{CASA}/pos/orders",
        json={"branch_code": "centro", "items": lines, "payment": {"method": "CASH"}, **extra},
        headers={**h, **key()},
    )


def test_menu_shows_each_products_groups(client: TestClient) -> None:
    latte = menu_product(client, CASA, "Latte")
    assert [g["name"]["es-MX"] for g in latte["modifier_groups"]] == ["Tamaño", "Leche", "Extras"]
    concha = menu_product(client, CASA, "Concha")
    assert concha["modifier_groups"] == []
    pour = menu_product(client, ORIGEN, "Pour over Chiapas")
    assert pour["modifier_groups"] == []


def test_sale_prices_sizes_and_extras_on_the_server(client: TestClient) -> None:
    latte = menu_product(client, CASA, "Latte")
    h = sign_in(client, CASA, "cajero", "Cajero-Demo-2026")
    r = sell(
        client,
        h,
        [
            {
                "product_id": latte["id"],
                "quantity": 2,
                "option_ids": [
                    option(latte, "Tamaño", "Grande"),
                    option(latte, "Leche", "Avena"),
                    option(latte, "Extras", "Shot extra"),
                    option(latte, "Extras", "Jarabe de vainilla"),
                ],
            }
        ],
    )
    assert r.status_code == 201, r.text
    item = r.json()["items"][0]
    assert item["unit_price_minor"] == 6200
    assert item["modifiers_total_minor"] == 1000 + 1200 + 1500 + 800
    assert item["line_total_minor"] == (6200 + 4500) * 2
    assert r.json()["total_minor"] == 21400
    assert {m["name"]["es-MX"] for m in item["modifiers"]} == {
        "Grande",
        "Avena",
        "Shot extra",
        "Jarabe de vainilla",
    }


def test_required_size_defaults_to_small(client: TestClient) -> None:
    americano = menu_product(client, CASA, "Americano")
    h = sign_in(client, CASA, "cajero", "Cajero-Demo-2026")
    r = sell(client, h, [{"product_id": americano["id"], "quantity": 1}])
    item = r.json()["items"][0]
    assert [m["name"]["es-MX"] for m in item["modifiers"]] == ["Chico"]
    assert item["line_total_minor"] == 4500


def test_invalid_option_choices_are_refused(client: TestClient) -> None:
    americano = menu_product(client, CASA, "Americano")
    latte = menu_product(client, CASA, "Latte")
    h = sign_in(client, CASA, "cajero", "Cajero-Demo-2026")
    # Milk isn't offered for an Americano.
    r = sell(
        client,
        h,
        [
            {
                "product_id": americano["id"],
                "quantity": 1,
                "option_ids": [option(latte, "Leche", "Avena")],
            }
        ],
    )
    assert r.json()["code"] == "orders.option_invalid"
    # Two sizes at once.
    both = [option(latte, "Tamaño", "Chico"), option(latte, "Tamaño", "Grande")]
    r = sell(client, h, [{"product_id": latte["id"], "quantity": 1, "option_ids": both}])
    assert r.json()["code"] == "orders.option_too_many"
    r = sell(client, h, [{"product_id": latte["id"], "quantity": 1, "option_ids": ["nope"]}])
    assert r.json()["code"] == "orders.option_invalid"


def test_reward_covers_the_drink_with_its_extras(client: TestClient) -> None:
    latte = menu_product(client, CASA, "Latte")
    h = sign_in(client, CASA, "admin", "CasaCafe-Demo-2026")
    customer = client.post(f"{CASA}/customers", json={"display_name": "Mods"}, headers=h).json()[
        "customer"
    ]
    client.post(
        f"{CASA}/customers/{customer['id']}/adjust",
        json={"stamps": 10, "reason": "prueba"},
        headers={**h, **key()},
    )
    grande = option(latte, "Tamaño", "Grande")
    r = sell(
        client,
        h,
        [{"product_id": latte["id"], "quantity": 1, "option_ids": [grande]}],
        customer_id=customer["id"],
        redeem_reward=True,
    )
    assert r.status_code == 201, r.text
    assert r.json()["discount_minor"] == 7200 and r.json()["total_minor"] == 0
    assert r.json()["payment"] is None


def test_owner_manages_groups_and_cashier_cannot(client: TestClient) -> None:
    h = sign_in(client, CASA, "admin", "CasaCafe-Demo-2026")
    r = client.post(
        f"{CASA}/catalog/modifier-groups",
        json={"name": {"es-MX": "Temperatura"}, "selection": "SINGLE", "is_required": False},
        headers=h,
    )
    assert r.status_code == 201, r.text
    gid = r.json()["id"]
    r = client.post(
        f"{CASA}/catalog/modifier-groups/{gid}/options",
        json={"name": {"es-MX": "Extra caliente"}, "price_delta_minor": 0},
        headers=h,
    )
    oid = r.json()["id"]
    concha = menu_product(client, CASA, "Concha")
    r = client.put(
        f"{CASA}/catalog/products/{concha['id']}/modifier-groups",
        json={"group_ids": [gid]},
        headers=h,
    )
    assert r.status_code == 204
    assert menu_product(client, CASA, "Concha")["modifier_groups"][0]["id"] == gid

    r = client.patch(
        f"{CASA}/catalog/modifier-options/{oid}",
        json={"version": 1, "price_delta_minor": 500},
        headers=h,
    )
    assert r.status_code == 204
    catalog = client.get(f"{CASA}/catalog").json()
    group = next(g for g in catalog["modifier_groups"] if g["id"] == gid)
    assert group["options"][0]["price_delta_minor"] == 500

    assert (
        client.post(f"{CASA}/catalog/modifier-groups/{gid}/archive", headers=h).status_code == 204
    )
    assert menu_product(client, CASA, "Concha")["modifier_groups"] == []

    # Another cafeteria's group can't be attached.
    h2 = sign_in(client, ORIGEN, "admin", "CafeOrigen-Demo-2026")
    foreign = client.post(
        f"{ORIGEN}/catalog/modifier-groups", json={"name": {"es-MX": "X"}}, headers=h2
    ).json()["id"]
    h = sign_in(client, CASA, "admin", "CasaCafe-Demo-2026")
    r = client.put(
        f"{CASA}/catalog/products/{concha['id']}/modifier-groups",
        json={"group_ids": [foreign]},
        headers=h,
    )
    assert r.status_code == 422 and r.json()["code"] == "catalog.group_invalid"

    h = sign_in(client, CASA, "cajero", "Cajero-Demo-2026")
    r = client.post(f"{CASA}/catalog/modifier-groups", json={"name": {"es-MX": "No"}}, headers=h)
    assert r.status_code == 403


def test_a_line_note_reaches_the_kitchen(client: TestClient) -> None:
    h = sign_in(client, CASA, "cajero", "Cajero-Demo-2026")
    latte = menu_product(client, CASA, "Latte")
    r = sell(client, h, [{"product_id": latte["id"], "quantity": 1, "note": "  sin canela  "}])
    assert r.status_code == 201, r.text
    assert r.json()["items"][0]["note"] == "sin canela"
    b = sign_in(client, CASA, "barista", "Barista-Demo-2026")
    board = client.get(f"{CASA}/kitchen/orders", params={"branch": "centro"}, headers=b).json()
    number = r.json()["number"]
    order = next(o for o in board if o["number"] == number)
    assert order["items"][0]["note"] == "sin canela"
    h = sign_in(client, CASA, "cajero", "Cajero-Demo-2026")
    too_long = {"product_id": latte["id"], "quantity": 1, "note": "x" * 141}
    assert sell(client, h, [too_long]).status_code == 422
