"""POS customer panel: last orders to repeat, favourites and totals."""

from __future__ import annotations

from collections.abc import Iterator

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import Engine

from app.main import create_app
from tests.integration.test_club import enrol
from tests.integration.test_modifiers import CASA, ORIGEN, menu_product, option, sell, sign_in


@pytest.fixture
def client(app_engine: Engine) -> Iterator[TestClient]:
    with TestClient(create_app()) as c:
        yield c


def test_activity_lists_last_orders_ready_to_repeat(client: TestClient) -> None:
    latte = menu_product(client, CASA, "Latte")
    concha = menu_product(client, CASA, "Concha")
    h = sign_in(client, CASA, "cajero", "Cajero-Demo-2026")
    customer = enrol(client, h, "Cliente Repetir")["customer"]

    r = client.get(f"{CASA}/pos/customers/{customer['id']}/activity")
    assert r.status_code == 200, r.text
    empty = r.json()
    assert empty["visits"] == 0 and empty["recent"] == [] and empty["last_visit_at"] is None

    avena = option(latte, "Leche", "Avena")
    first = sell(
        client,
        h,
        [{"product_id": latte["id"], "quantity": 2, "option_ids": [avena], "note": "sin canela"}],
        customer_id=customer["id"],
    ).json()
    second = sell(
        client, h, [{"product_id": concha["id"], "quantity": 1}], customer_id=customer["id"]
    ).json()

    act = client.get(f"{CASA}/pos/customers/{customer['id']}/activity").json()
    assert act["visits"] == 2
    assert act["spent_minor"] == first["total_minor"] + second["total_minor"]
    assert act["avg_ticket_minor"] == act["spent_minor"] // 2
    assert [o["number"] for o in act["recent"]] == [second["number"], first["number"]]
    line = act["recent"][1]["lines"][0]
    assert line["product_id"] == latte["id"]
    assert line["quantity"] == 2
    assert avena in line["option_ids"]
    assert line["note"] == "sin canela"
    assert act["favourites"][0]["name"]["es-MX"] == "Latte"

    # The stored lines are valid input for a new sale (the "repeat" button).
    again = sell(
        client,
        h,
        [
            {
                "product_id": ln["product_id"],
                "quantity": ln["quantity"],
                "option_ids": ln["option_ids"],
                "note": ln["note"],
            }
            for ln in act["recent"][1]["lines"]
        ],
        customer_id=customer["id"],
    )
    assert again.status_code == 201, again.text
    assert again.json()["total_minor"] == first["total_minor"]


def test_activity_is_per_cafeteria_and_needs_the_pos(client: TestClient) -> None:
    h = sign_in(client, CASA, "cajero", "Cajero-Demo-2026")
    customer = enrol(client, h, "Cliente Aislado")["customer"]

    sign_in(client, ORIGEN, "admin", "CafeOrigen-Demo-2026")
    r = client.get(f"{ORIGEN}/pos/customers/{customer['id']}/activity")
    assert r.status_code == 404
    assert r.json()["code"] == "customers.not_found"
    assert client.get(f"{ORIGEN}/pos/customers/not-a-uuid/activity").status_code == 404

    client.cookies.clear()
    assert client.get(f"{CASA}/pos/customers/{customer['id']}/activity").status_code == 401
