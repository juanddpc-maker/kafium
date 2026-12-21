"""POS sale, kitchen flow and today's sales through the API (Entrega 2)."""

from __future__ import annotations

import uuid
from collections.abc import Iterator

import pytest
import sqlalchemy.exc
from fastapi.testclient import TestClient
from sqlalchemy import Engine, text

from app.core.db import DbContext, Scope, tenant_tx
from app.main import create_app
from app.modules.orders.service import included_tax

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


def product_id(c: TestClient, prefix: str, name: str) -> str:
    menu = c.get(f"{prefix}/public/menu").json()
    return next(
        p["id"] for cat in menu["categories"] for p in cat["products"] if p["name"]["es-MX"] == name
    )


def sale(lines: list[tuple[str, int]], **payment: object) -> dict:
    return {
        "branch_code": "centro",
        "customer_label": "Ana",
        "items": [{"product_id": pid, "quantity": q} for pid, q in lines],
        "payment": {"method": "CASH", **payment},
    }


def key() -> dict[str, str]:
    return {"Idempotency-Key": str(uuid.uuid4())}


def test_tax_included_is_integer_and_rounded() -> None:
    assert included_tax(11600) == 1600
    assert included_tax(4500) == 621  # 620.69 -> 621
    assert included_tax(0) == 0


def test_cashier_sells_and_the_api_computes_the_total(client: TestClient) -> None:
    americano = product_id(client, CASA, "Americano")
    concha = product_id(client, CASA, "Concha")
    h = sign_in(client, CASA, "cajero", "Cajero-Demo-2026")
    body = sale([(americano, 2), (concha, 1)], tendered_minor=20000)
    body["total_minor"] = 1  # unknown fields are refused, client totals never count
    r = client.post(f"{CASA}/pos/orders", json=body, headers={**h, **key()})
    assert r.status_code == 422

    del body["total_minor"]
    r = client.post(f"{CASA}/pos/orders", json=body, headers={**h, **key()})
    assert r.status_code == 201, r.text
    order = r.json()
    assert order["total_minor"] == 2 * 4500 + 2800
    assert order["tax_minor"] == included_tax(11800)
    assert order["payment"] == {
        "method": "CASH",
        "amount_minor": 11800,
        "tendered_minor": 20000,
        "change_minor": 8200,
    }
    assert order["fulfillment_status"] == "PENDING"
    assert order["number"] >= 1
    assert [i["name"]["es-MX"] for i in order["items"]] == ["Americano", "Concha"]


def test_same_idempotency_key_does_not_charge_twice(client: TestClient) -> None:
    latte = product_id(client, CASA, "Latte")
    h = sign_in(client, CASA, "cajero", "Cajero-Demo-2026")
    k = key()
    body = sale([(latte, 1)])
    first = client.post(f"{CASA}/pos/orders", json=body, headers={**h, **k})
    again = client.post(f"{CASA}/pos/orders", json=body, headers={**h, **k})
    assert first.status_code == 201 and again.status_code == 200
    assert again.headers["Idempotent-Replayed"] == "true"
    assert first.json()["id"] == again.json()["id"]

    other = client.post(f"{CASA}/pos/orders", json=sale([(latte, 3)]), headers={**h, **k})
    assert other.status_code == 422 and other.json()["code"] == "idempotency.key_reused"

    r = client.post(f"{CASA}/pos/orders", json=body, headers=h)
    assert r.status_code == 400 and r.json()["code"] == "idempotency.key_required"


def test_sale_validation(client: TestClient) -> None:
    latte = product_id(client, CASA, "Latte")
    pour = product_id(client, ORIGEN, "Pour over Chiapas")
    h = sign_in(client, CASA, "cajero", "Cajero-Demo-2026")

    r = client.post(
        f"{CASA}/pos/orders", json=sale([(latte, 1)], tendered_minor=100), headers={**h, **key()}
    )
    assert r.json()["code"] == "orders.cash_insufficient"

    # Another cafeteria's product is simply "not available" here.
    r = client.post(f"{CASA}/pos/orders", json=sale([(pour, 1)]), headers={**h, **key()})
    assert r.status_code == 422 and r.json()["code"] == "orders.product_unavailable"

    body = sale([(latte, 1)])
    body["branch_code"] = "principal"  # Café Origen's branch
    r = client.post(f"{CASA}/pos/orders", json=body, headers={**h, **key()})
    assert r.json()["code"] == "orders.branch_invalid"

    card = {**sale([(latte, 1)]), "payment": {"method": "CARD", "reference": "4111111111111111"}}
    r = client.post(f"{CASA}/pos/orders", json=card, headers={**h, **key()})
    assert r.status_code == 422 and r.json()["code"] == "orders.reference_invalid"

    card["payment"]["reference"] = "AUT 123456"
    r = client.post(f"{CASA}/pos/orders", json=card, headers={**h, **key()})
    assert r.status_code == 201 and r.json()["payment"]["change_minor"] == 0


def test_permissions_and_csrf(client: TestClient) -> None:
    latte = product_id(client, CASA, "Latte")
    h = sign_in(client, CASA, "cajero", "Cajero-Demo-2026")
    r = client.post(
        f"{CASA}/pos/orders",
        json=sale([(latte, 1)]),
        headers={**ORIGIN, **key()},  # no CSRF token
    )
    assert r.status_code == 403
    assert client.get(f"{CASA}/kitchen/orders?branch=centro").status_code == 403
    assert client.get(f"{CASA}/sales/today").status_code == 403
    r = client.post(f"{CASA}/pos/orders", json=sale([(latte, 1)]), headers={**h, **key()})
    assert r.status_code == 201


def test_kitchen_moves_an_order_forward_only(client: TestClient) -> None:
    capuchino = product_id(client, CASA, "Capuchino")
    h = sign_in(client, CASA, "cajero", "Cajero-Demo-2026")
    order = client.post(
        f"{CASA}/pos/orders", json=sale([(capuchino, 1)]), headers={**h, **key()}
    ).json()

    h = sign_in(client, CASA, "admin", "CasaCafe-Demo-2026")
    board = client.get(f"{CASA}/kitchen/orders?branch=centro").json()
    assert order["id"] in [o["id"] for o in board]
    otay = client.get(f"{CASA}/kitchen/orders?branch=otay").json()
    assert order["id"] not in [o["id"] for o in otay]

    url = f"{CASA}/kitchen/orders/{order['id']}/status"
    r = client.post(url, json={"to": "READY", "version": 1}, headers=h)
    assert r.status_code == 409 and r.json()["code"] == "orders.invalid_transition"
    r = client.post(url, json={"to": "PREPARING", "version": 1}, headers=h)
    assert r.status_code == 200 and r.json()["fulfillment_status"] == "PREPARING"
    r = client.post(url, json={"to": "READY", "version": 1}, headers=h)
    assert r.json()["code"] == "orders.version_conflict"
    r = client.post(url, json={"to": "READY", "version": 2}, headers=h)
    assert r.json()["fulfillment_status"] == "READY"
    r = client.post(url, json={"to": "COMPLETED", "version": 3}, headers=h)
    assert r.json()["fulfillment_status"] == "COMPLETED"
    board = client.get(f"{CASA}/kitchen/orders?branch=centro").json()
    assert order["id"] not in [o["id"] for o in board]

    # Café Origen's staff can't see or move it.
    h2 = sign_in(client, ORIGEN, "admin", "CafeOrigen-Demo-2026")
    r = client.post(
        f"{ORIGEN}/kitchen/orders/{order['id']}/status",
        json={"to": "PREPARING", "version": 4},
        headers=h2,
    )
    assert r.status_code == 404


def test_sales_today_counts_only_own_cafeteria(client: TestClient) -> None:
    flat = product_id(client, ORIGEN, "Flat white")
    h = sign_in(client, ORIGEN, "admin", "CafeOrigen-Demo-2026")
    before = client.get(f"{ORIGEN}/sales/today").json()
    body = {**sale([(flat, 2)]), "branch_code": "principal"}
    r = client.post(f"{ORIGEN}/pos/orders", json=body, headers={**h, **key()})
    assert r.status_code == 201, r.text
    after = client.get(f"{ORIGEN}/sales/today").json()
    assert after["orders"] == before["orders"] + 1
    assert after["sales_minor"] == before["sales_minor"] + 12800
    assert after["recent"][0]["id"] == r.json()["id"]
    assert all(o["branch_code"] == "principal" for o in after["recent"])


def test_order_lines_and_payments_are_append_only(client: TestClient, app_engine: Engine) -> None:
    latte = product_id(client, CASA, "Latte")
    h = sign_in(client, CASA, "cajero", "Cajero-Demo-2026")
    order = client.post(f"{CASA}/pos/orders", json=sale([(latte, 1)]), headers={**h, **key()})
    oid = order.json()["id"]
    with tenant_tx(DbContext(scope=Scope.SYSTEM), app_engine) as s:
        tid = s.execute(
            text("SELECT id FROM kafium.tenants WHERE slug = 'casacafe'")
        ).scalar_one_or_none()
    ctx = DbContext(scope=Scope.TENANT, tenant_id=tid)
    for stmt in (
        "UPDATE kafium.order_items SET unit_price_minor = 1 WHERE order_id = :id",
        "UPDATE kafium.payments SET amount_minor = 1 WHERE order_id = :id",
        "DELETE FROM kafium.order_status_history WHERE order_id = :id",
    ):
        with pytest.raises(sqlalchemy.exc.DBAPIError):
            with tenant_tx(ctx, app_engine) as s:
                s.execute(text(stmt), {"id": oid})


def test_snapshot_keeps_the_price_after_the_menu_changes(client: TestClient) -> None:
    h = sign_in(client, CASA, "admin", "CasaCafe-Demo-2026")
    cat = client.post(f"{CASA}/catalog/categories", json={"name": {"es-MX": "Snap"}}, headers=h)
    prod = client.post(
        f"{CASA}/catalog/products",
        json={"category_id": cat.json()["id"], "name": {"es-MX": "Snap"}, "price_minor": 1000},
        headers=h,
    ).json()["id"]
    order = client.post(f"{CASA}/pos/orders", json=sale([(prod, 1)]), headers={**h, **key()})
    client.patch(
        f"{CASA}/catalog/products/{prod}",
        json={"version": 1, "price_minor": 9999, "name": {"es-MX": "Renamed"}},
        headers=h,
    )
    recent = client.get(f"{CASA}/sales/today").json()["recent"]
    snap = next(o for o in recent if o["id"] == order.json()["id"])
    assert snap["items"][0]["name"]["es-MX"] == "Snap"
    assert snap["total_minor"] == 1000


def test_barista_works_the_kitchen_but_cannot_sell(client: TestClient) -> None:
    latte = product_id(client, CASA, "Latte")
    h = sign_in(client, CASA, "barista", "Barista-Demo-2026")
    assert client.get(f"{CASA}/kitchen/orders?branch=centro").status_code == 200
    r = client.post(f"{CASA}/pos/orders", json=sale([(latte, 1)]), headers={**h, **key()})
    assert r.status_code == 403
    assert client.get(f"{CASA}/sales/today").status_code == 403
