"""Customers, card links and Club stamps through the API (Entrega 3)."""

from __future__ import annotations

import uuid
from collections.abc import Iterator

import pytest
import sqlalchemy.exc
from fastapi.testclient import TestClient
from sqlalchemy import Engine, text

from app.core.db import DbContext, Scope, tenant_tx
from app.main import create_app
from app.modules.club.schemas import normalize_phone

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


def product_id(c: TestClient, prefix: str, name: str) -> str:
    menu = c.get(f"{prefix}/public/menu").json()
    return next(
        p["id"] for cat in menu["categories"] for p in cat["products"] if p["name"]["es-MX"] == name
    )


def unique_phone() -> str:
    # Uniform random digits (the leading digits of a UUID are not).
    return "664" + str(uuid.uuid4().int)[-7:]


def enrol(c: TestClient, h: dict[str, str], name: str = "Cliente Prueba") -> dict:
    r = c.post(f"{CASA}/customers", json={"display_name": name, "phone": unique_phone()}, headers=h)
    assert r.status_code == 201, r.text
    return r.json()


def test_phone_normalisation() -> None:
    assert normalize_phone("664 123 4567") == "+526641234567"
    assert normalize_phone("+1 (619) 555-0100") == "+16195550100"
    assert normalize_phone("") is None
    with pytest.raises(ValueError):
        normalize_phone("12345")


def test_cashier_enrols_and_the_card_link_shows_the_card(client: TestClient) -> None:
    h = sign_in(client, CASA, "cajero", "Cajero-Demo-2026")
    created = enrol(client, h, "María José Ruiz")
    customer, token = created["customer"], created["card_token"]
    assert customer["balance_stamps"] == 0 and customer["has_card_link"]
    assert customer["phone"].startswith("+52664")

    card = client.post(f"{CASA}/public/club/card", json={"token": token}).json()
    assert card["first_name"] == "María"
    assert card["customer_code"] == customer["customer_code"]
    assert card["stamps_required"] == 10
    assert "phone" not in card and "display_name" not in card

    # The same link doesn't open another cafeteria's club.
    r = client.post(f"{ORIGEN}/public/club/card", json={"token": token})
    assert r.status_code == 404

    # A new link replaces the old one.
    new = client.post(f"{CASA}/customers/{customer['id']}/card-link", headers=h).json()
    assert client.post(f"{CASA}/public/club/card", json={"token": token}).status_code == 404
    assert client.post(f"{CASA}/public/club/card", json={"token": new["card_token"]}).is_success

    found = client.get(f"{CASA}/customers", params={"q": customer["customer_code"]}).json()
    assert found[0]["id"] == customer["id"]


def test_duplicate_phone_is_refused(client: TestClient) -> None:
    h = sign_in(client, CASA, "admin", "CasaCafe-Demo-2026")
    phone = unique_phone()
    assert client.post(
        f"{CASA}/customers", json={"display_name": "Uno", "phone": phone}, headers=h
    ).is_success
    r = client.post(f"{CASA}/customers", json={"display_name": "Dos", "phone": phone}, headers=h)
    assert r.status_code == 409 and r.json()["code"] == "customers.phone_taken"
    # Another cafeteria can have the same phone: accounts are per cafeteria.
    h2 = sign_in(client, ORIGEN, "admin", "CafeOrigen-Demo-2026")
    r = client.post(f"{ORIGEN}/customers", json={"display_name": "Uno", "phone": phone}, headers=h2)
    assert r.status_code == 201


def test_sale_earns_stamps_and_a_full_card_gets_a_free_drink(client: TestClient) -> None:
    americano = product_id(client, CASA, "Americano")
    latte = product_id(client, CASA, "Latte")
    concha = product_id(client, CASA, "Concha")  # not stamp-eligible
    h = sign_in(client, CASA, "cajero", "Cajero-Demo-2026")
    customer = enrol(client, h)["customer"]

    def sell(lines: list[tuple[str, int]], redeem: bool = False):
        return client.post(
            f"{CASA}/pos/orders",
            json={
                "branch_code": "centro",
                "items": [{"product_id": p, "quantity": q} for p, q in lines],
                "payment": {"method": "CASH"},
                "customer_id": customer["id"],
                "redeem_reward": redeem,
            },
            headers={**h, **key()},
        )

    r = sell([(americano, 3), (concha, 2)])
    assert r.status_code == 201, r.text
    assert r.json()["stamps_earned"] == 3
    assert r.json()["customer"]["balance_stamps"] == 3

    r = sell([(americano, 1)], redeem=True)
    assert r.json()["code"] == "loyalty.not_enough_stamps"

    sell([(americano, 7)])
    r = sell([(latte, 1), (americano, 1)], redeem=True)
    assert r.status_code == 201, r.text
    order = r.json()
    assert order["discount_minor"] == 6200  # the dearer eligible item is free
    assert order["total_minor"] == 4500
    assert order["reward_redeemed"] and order["stamps_earned"] == 1
    assert order["customer"]["balance_stamps"] == 10 - 10 + 1

    detail = client.get(f"{CASA}/customers/{customer['id']}").json()
    assert [h["type"] for h in detail["history"]][:2] in (["EARN", "REDEEM"], ["REDEEM", "EARN"])
    assert detail["rewards_redeemed"] == 1 and detail["lifetime_stamps"] == 11


def test_retried_sale_does_not_add_stamps_twice(client: TestClient) -> None:
    latte = product_id(client, CASA, "Latte")
    h = sign_in(client, CASA, "cajero", "Cajero-Demo-2026")
    customer = enrol(client, h)["customer"]
    body = {
        "branch_code": "centro",
        "items": [{"product_id": latte, "quantity": 2}],
        "payment": {"method": "CASH"},
        "customer_id": customer["id"],
    }
    k = key()
    assert client.post(f"{CASA}/pos/orders", json=body, headers={**h, **k}).status_code == 201
    assert client.post(f"{CASA}/pos/orders", json=body, headers={**h, **k}).status_code == 200
    assert client.get(f"{CASA}/customers/{customer['id']}").json()["balance_stamps"] == 2


def test_other_cafeterias_customer_cannot_be_used(client: TestClient) -> None:
    h2 = sign_in(client, ORIGEN, "admin", "CafeOrigen-Demo-2026")
    foreign = client.post(
        f"{ORIGEN}/customers", json={"display_name": "Externo"}, headers=h2
    ).json()["customer"]
    latte = product_id(client, CASA, "Latte")
    h = sign_in(client, CASA, "cajero", "Cajero-Demo-2026")
    r = client.post(
        f"{CASA}/pos/orders",
        json={
            "branch_code": "centro",
            "items": [{"product_id": latte, "quantity": 1}],
            "payment": {"method": "CASH"},
            "customer_id": foreign["id"],
        },
        headers={**h, **key()},
    )
    assert r.status_code == 422 and r.json()["code"] == "orders.customer_invalid"
    assert client.get(f"{CASA}/customers/{foreign['id']}").status_code == 404


def test_manual_adjust_needs_permission_and_never_goes_negative(client: TestClient) -> None:
    h = sign_in(client, CASA, "cajero", "Cajero-Demo-2026")
    customer = enrol(client, h)["customer"]
    url = f"{CASA}/customers/{customer['id']}/adjust"
    r = client.post(url, json={"stamps": 2, "reason": "x"}, headers={**h, **key()})
    assert r.status_code == 403

    h = sign_in(client, CASA, "admin", "CasaCafe-Demo-2026")
    k = key()
    r = client.post(url, json={"stamps": 2, "reason": "Compra sin tarjeta"}, headers={**h, **k})
    assert r.json()["balance_stamps"] == 2
    r = client.post(url, json={"stamps": 2, "reason": "Compra sin tarjeta"}, headers={**h, **k})
    assert r.json()["balance_stamps"] == 2  # same key: applied once
    r = client.post(url, json={"stamps": -5, "reason": "Error"}, headers={**h, **key()})
    assert r.status_code == 422 and r.json()["code"] == "loyalty.balance_negative"


def test_owner_changes_the_club_rules(client: TestClient) -> None:
    h = sign_in(client, ORIGEN, "admin", "CafeOrigen-Demo-2026")
    current = client.get(f"{ORIGEN}/loyalty/settings").json()
    r = client.put(
        f"{ORIGEN}/loyalty/settings",
        json={
            "version": current["version"],
            "is_active": True,
            "stamps_required": 8,
            "reward": {"es-MX": "Un pan gratis"},
        },
        headers=h,
    )
    assert r.status_code == 200, r.text
    public = client.get(f"{ORIGEN}/public/club").json()
    assert public == {"is_active": True, "stamps_required": 8, "reward": {"es-MX": "Un pan gratis"}}
    assert client.get(f"{CASA}/public/club").json()["stamps_required"] == 10
    r = client.put(
        f"{ORIGEN}/loyalty/settings",
        json={**r.json(), "version": current["version"], "reward": {"es-MX": "x"}},
        headers=h,
    )
    assert r.status_code == 409


def test_ledger_is_append_only(client: TestClient, app_engine: Engine) -> None:
    with tenant_tx(DbContext(scope=Scope.PLATFORM), app_engine) as s:
        tid = s.execute(text("SELECT id FROM kafium.tenants WHERE slug = 'casacafe'")).scalar_one()
    ctx = DbContext(scope=Scope.TENANT, tenant_id=tid)
    with tenant_tx(ctx, app_engine) as s:
        assert s.execute(text("SELECT count(*) FROM kafium.loyalty_transactions")).scalar_one()
    for stmt in (
        "UPDATE kafium.loyalty_transactions SET stamps = 99",
        "DELETE FROM kafium.loyalty_transactions",
    ):
        with pytest.raises(sqlalchemy.exc.DBAPIError):
            with tenant_tx(ctx, app_engine) as s:
                s.execute(text(stmt))
    with pytest.raises(sqlalchemy.exc.IntegrityError):
        with tenant_tx(ctx, app_engine) as s:
            s.execute(text("UPDATE kafium.loyalty_accounts SET balance_stamps = -1"))


def test_demo_card_link_works(client: TestClient) -> None:
    r = client.post(f"{CASA}/public/club/card", json={"token": "demo-casacafe-ana-tarjeta-2026"})
    assert r.status_code == 200 and r.json()["first_name"] == "Ana"
    r = client.post(f"{CASA}/public/club/card", json={"token": "x" * 30})
    assert r.status_code == 404


@pytest.mark.parametrize(
    "q",
    ["ANA7-K3QM", "ana7k3qm", "ANA7", "ana", "López", "lopez", "ana lopez", "LOPEZ ANA", "4567"],
)
def test_pos_finds_a_customer_by_code_name_or_phone(client: TestClient, q: str) -> None:
    h = sign_in(client, CASA, "cajero", "Cajero-Demo-2026")
    r = client.get(f"{CASA}/customers", params={"q": q}, headers=h)
    assert r.status_code == 200, r.text
    assert "Ana López" in [c["display_name"] for c in r.json()]


def test_search_needs_every_word_and_stays_in_its_cafeteria(client: TestClient) -> None:
    h = sign_in(client, CASA, "cajero", "Cajero-Demo-2026")
    names = [
        c["display_name"]
        for c in client.get(f"{CASA}/customers", params={"q": "ana perez"}, headers=h).json()
    ]
    assert "Ana López" not in names and "Luis Pérez" not in names
    h2 = sign_in(client, ORIGEN, "admin", "CafeOrigen-Demo-2026")
    r = client.get(f"{ORIGEN}/customers", params={"q": "lopez"}, headers=h2)
    assert r.status_code == 200
    assert "Ana López" not in [c["display_name"] for c in r.json()]
