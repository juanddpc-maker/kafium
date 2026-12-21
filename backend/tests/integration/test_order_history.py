"""Pedidos: look up an order already delivered, with its payment and change."""

from __future__ import annotations

import datetime as dt
import uuid
from collections.abc import Iterator

import psycopg
import pytest
from fastapi.testclient import TestClient
from sqlalchemy import Engine

from app.core.config import Settings
from app.core.migrations import to_psycopg_url
from app.main import create_app
from tests.integration.test_club import enrol
from tests.integration.test_modifiers import CASA, ORIGEN, key, menu_product, option, sign_in


@pytest.fixture
def client(app_engine: Engine) -> Iterator[TestClient]:
    with TestClient(create_app()) as c:
        yield c


def cash_sale(c: TestClient, h: dict, lines: list[dict], tendered: int, **extra: object) -> dict:
    r = c.post(
        f"{CASA}/pos/orders",
        json={
            "branch_code": "centro",
            "items": lines,
            "payment": {"method": "CASH", "tendered_minor": tendered},
            **extra,
        },
        headers={**h, **key()},
    )
    assert r.status_code == 201, r.text
    return r.json()


def test_delivered_order_shows_change_lines_and_timeline(client: TestClient) -> None:
    latte = menu_product(client, CASA, "Latte")
    avena = option(latte, "Leche", "Avena")
    big = next(v for v in latte["variants"] if v["name"]["es-MX"] == "16 oz")
    h = sign_in(client, CASA, "cajero", "Cajero-Demo-2026")
    name = f"Historial {uuid.uuid4().hex[:6]}"
    customer = enrol(client, h, name)["customer"]
    order = cash_sale(
        client,
        h,
        [
            {
                "product_id": latte["id"],
                "variant_id": big["id"],
                "quantity": 1,
                "option_ids": [avena],
                "note": "sin canela",
            }
        ],
        tendered=50000,
        customer_id=customer["id"],
    )
    # The barista delivers it.
    b = sign_in(client, CASA, "barista", "Barista-Demo-2026")
    for v, to in enumerate(("PREPARING", "READY", "COMPLETED"), start=1):
        r = client.post(
            f"{CASA}/kitchen/orders/{order['id']}/status", json={"to": to, "version": v}, headers=b
        )
        assert r.status_code == 200, r.text

    # The cashier finds it among today's orders, by number, customer name or amount.
    sign_in(client, CASA, "cajero", "Cajero-Demo-2026")
    for q in (str(order["number"]), f"#{order['number']}", name.lower(), customer["customer_code"]):
        found = client.get(f"{CASA}/orders", params={"q": q}).json()
        assert order["id"] in [o["id"] for o in found["orders"]], q
    pesos = f"${order['total_minor'] // 100}.{order['total_minor'] % 100:02d}"
    found = client.get(f"{CASA}/orders", params={"q": pesos}).json()
    assert order["id"] in [o["id"] for o in found["orders"]]
    assert found["today_only"] is True

    row = next(o for o in found["orders"] if o["id"] == order["id"])
    assert row["fulfillment_status"] == "COMPLETED"
    assert row["method"] == "CASH" and row["tendered_minor"] == 50000
    assert row["change_minor"] == 50000 - order["total_minor"]
    assert row["customer_name"] == name and row["items"] == 1
    assert row["cashier"]

    done = client.get(f"{CASA}/orders", params={"status": "completed"}).json()
    assert order["id"] in [o["id"] for o in done["orders"]]
    still_open = client.get(f"{CASA}/orders", params={"status": "open"}).json()
    assert order["id"] not in [o["id"] for o in still_open["orders"]]
    card = client.get(f"{CASA}/orders", params={"method": "CARD"}).json()
    assert order["id"] not in [o["id"] for o in card["orders"]]
    mine = client.get(f"{CASA}/orders", params={"customer": customer["id"]}).json()
    assert [o["id"] for o in mine["orders"]] == [order["id"]]

    detail = client.get(f"{CASA}/orders/{order['id']}").json()
    o = detail["order"]
    assert o["payment"]["change_minor"] == 50000 - order["total_minor"]
    line = o["items"][0]
    assert line["variant"]["es-MX"] == "16 oz" and line["note"] == "sin canela"
    assert [m["name"]["es-MX"] for m in line["modifiers"]] == ["Avena"]
    steps = [(t["machine"], t["to_status"]) for t in detail["timeline"]]
    assert ("PAYMENT", "PAID") in steps
    assert steps[-1] == ("ORDER", "COMPLETED") or ("FULFILLMENT", "COMPLETED") in steps
    assert all(t["by"] for t in detail["timeline"])
    barista_steps = [t for t in detail["timeline"] if t["to_status"] == "READY"]
    assert barista_steps and barista_steps[0]["by"] != detail["cashier"]


def test_cashier_sees_today_only_owner_any_date(
    client: TestClient, settings: Settings, prepared_db: str
) -> None:
    concha = menu_product(client, CASA, "Concha")
    h = sign_in(client, CASA, "admin", "CasaCafe-Demo-2026")
    order = cash_sale(client, h, [{"product_id": concha["id"], "quantity": 1}], tendered=10000)
    # Test-only: move that sale 10 days back (superuser connection to the test DB).
    with psycopg.connect(
        to_psycopg_url(settings.admin_database_url(prepared_db)), autocommit=True
    ) as conn:
        conn.execute(
            "UPDATE kafium.orders SET business_date = business_date - 10 WHERE id = %s",
            (order["id"],),
        )
    today = client.get(f"{CASA}/orders").json()
    assert order["id"] not in [o["id"] for o in today["orders"]]
    old_date = (dt.date.fromisoformat(today["today"]) - dt.timedelta(days=10)).isoformat()
    past = client.get(f"{CASA}/orders", params={"from": old_date, "to": old_date}).json()
    assert order["id"] in [o["id"] for o in past["orders"]]
    assert past["today_only"] is False
    assert client.get(f"{CASA}/orders/{order['id']}").status_code == 200

    # The cashier is held to today, whatever dates they ask for.
    sign_in(client, CASA, "cajero", "Cajero-Demo-2026")
    r = client.get(f"{CASA}/orders", params={"from": old_date, "to": old_date}).json()
    assert r["today_only"] is True and r["date_from"] == today["today"]
    assert order["id"] not in [o["id"] for o in r["orders"]]
    r = client.get(f"{CASA}/orders/{order['id']}")
    assert r.status_code == 404 and r.json()["code"] == "orders.not_found"

    # Range checks.
    sign_in(client, CASA, "admin", "CasaCafe-Demo-2026")
    r = client.get(f"{CASA}/orders", params={"from": "2026-02-01", "to": "2026-01-01"})
    assert r.status_code == 422 and r.json()["code"] == "orders.range_invalid"
    r = client.get(f"{CASA}/orders", params={"from": "2020-01-01", "to": "2026-01-01"})
    assert r.json()["code"] == "orders.range_too_long"


def test_orders_are_per_cafeteria_and_need_permission(client: TestClient) -> None:
    concha = menu_product(client, CASA, "Concha")
    h = sign_in(client, CASA, "cajero", "Cajero-Demo-2026")
    order = cash_sale(client, h, [{"product_id": concha["id"], "quantity": 1}], tendered=5000)

    sign_in(client, ORIGEN, "admin", "CafeOrigen-Demo-2026")
    listed = client.get(f"{ORIGEN}/orders").json()
    assert order["id"] not in [o["id"] for o in listed["orders"]]
    assert client.get(f"{ORIGEN}/orders/{order['id']}").status_code == 404
    assert client.get(f"{ORIGEN}/orders/not-a-uuid").status_code == 404

    # The barista has neither orders.read nor the POS.
    sign_in(client, CASA, "barista", "Barista-Demo-2026")
    assert client.get(f"{CASA}/orders").status_code == 403
    assert client.get(f"{CASA}/orders/{order['id']}").status_code == 403

    client.cookies.clear()
    assert client.get(f"{CASA}/orders").status_code == 401
