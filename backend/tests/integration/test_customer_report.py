"""Reportes → Clientes: who buys most, monthly average, new vs returning, inactive."""

from __future__ import annotations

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
from tests.integration.test_modifiers import CASA, ORIGEN, key, menu_product, sell, sign_in


@pytest.fixture
def client(app_engine: Engine) -> Iterator[TestClient]:
    with TestClient(create_app()) as c:
        yield c


@pytest.fixture(autouse=True)
def quiet_period(settings: Settings, prepared_db: str) -> None:
    """Test-only (superuser connection to the test DB, which outlives runs):
    move Club sales of earlier runs two years back, so each test's customer
    ranks in the report's top 50 however many customers earlier runs left."""
    with psycopg.connect(
        to_psycopg_url(settings.admin_database_url(prepared_db)), autocommit=True
    ) as conn:
        conn.execute(
            "UPDATE kafium.orders SET business_date = business_date - 730 "
            "WHERE customer_id IS NOT NULL AND business_date > current_date - 400"
        )


def find(rows: list[dict], cid: str) -> dict | None:
    return next((r for r in rows if r["id"] == cid), None)


def test_customer_report_ranks_buyers_with_their_averages(client: TestClient) -> None:
    latte = menu_product(client, CASA, "Latte")
    concha = menu_product(client, CASA, "Concha")
    h = sign_in(client, CASA, "admin", "CasaCafe-Demo-2026")
    name = f"Reporte {uuid.uuid4().hex[:6]}"
    customer = enrol(client, h, name)["customer"]
    before = client.get(f"{CASA}/reports/customers").json()["summary"]

    a = sell(client, h, [{"product_id": latte["id"], "quantity": 2}], customer_id=customer["id"])
    b = sell(client, h, [{"product_id": concha["id"], "quantity": 1}], customer_id=customer["id"])
    anonymous = sell(client, h, [{"product_id": concha["id"], "quantity": 1}])
    spent = a.json()["total_minor"] + b.json()["total_minor"]

    r = client.get(f"{CASA}/reports/customers")
    assert r.status_code == 200, r.text
    report = r.json()
    row = find(report["top"], customer["id"])
    assert row is not None
    assert row["name"] == name and row["visits"] == 2 and row["spent_minor"] == spent
    assert row["avg_ticket_minor"] == spent // 2
    assert row["favourite"]["es-MX"] == "Latte"
    assert row["monthly_avg_minor"] > 0 and row["visits_per_month"] > 0
    s = report["summary"]
    assert s["club_sales_minor"] - before["club_sales_minor"] == spent
    assert s["sales_minor"] - before["sales_minor"] == spent + anonymous.json()["total_minor"]
    assert s["club_orders"] - before["club_orders"] == 2
    assert s["new_customers"] >= 1
    # Sorted by visits too.
    by_visits = client.get(f"{CASA}/reports/customers", params={"sort": "visits"}).json()["top"]
    assert [x["visits"] for x in by_visits] == sorted(
        (x["visits"] for x in by_visits), reverse=True
    )


def test_customers_away_30_days_are_listed(
    client: TestClient, settings: Settings, prepared_db: str
) -> None:
    concha = menu_product(client, CASA, "Concha")
    h = sign_in(client, CASA, "admin", "CasaCafe-Demo-2026")
    customer = enrol(client, h, f"Ausente {uuid.uuid4().hex[:6]}")["customer"]
    # A big spender (99 conchas), so customers of earlier runs that now look
    # inactive too can't push this one out of the 20 listed.
    order = sell(
        client, h, [{"product_id": concha["id"], "quantity": 99}], customer_id=customer["id"]
    )
    # Test-only (superuser connection to the test DB): move that sale 120 days
    # back, past the report's default 90-day window, and block the absent
    # customers of earlier runs so they can't crowd this one out of the list.
    url = to_psycopg_url(settings.admin_database_url(prepared_db))
    with psycopg.connect(url, autocommit=True) as conn:
        conn.execute(
            "UPDATE kafium.orders SET business_date = business_date - 120 WHERE id = %s",
            (order.json()["id"],),
        )
        conn.execute(
            "UPDATE kafium.customers SET status = 'BLOCKED' "
            "WHERE display_name LIKE 'Ausente %%' AND id <> %s",
            (customer["id"],),
        )
    report = client.get(f"{CASA}/reports/customers").json()
    away = find(report["inactive"], customer["id"])
    assert away is not None and away["days_away"] >= 120 and away["lifetime_visits"] == 1
    assert find(report["top"], customer["id"]) is None  # no purchase in the last 90 days


def test_customer_report_is_private_and_per_cafeteria(client: TestClient) -> None:
    h = sign_in(client, CASA, "cajero", "Cajero-Demo-2026")
    assert client.get(f"{CASA}/reports/customers").status_code == 403
    customer = enrol(client, h, f"Aislado {uuid.uuid4().hex[:6]}")["customer"]
    concha = menu_product(client, CASA, "Concha")
    sell(client, h, [{"product_id": concha["id"], "quantity": 1}], customer_id=customer["id"])
    sign_in(client, ORIGEN, "admin", "CafeOrigen-Demo-2026")
    report = client.get(f"{ORIGEN}/reports/customers").json()
    assert find(report["top"], customer["id"]) is None
    assert find(report["inactive"], customer["id"]) is None
    r = client.get(f"{ORIGEN}/reports/customers", params={"from": "2026-12-10", "to": "2026-12-01"})
    assert r.json()["code"] == "reports.range_invalid"


def test_redeemed_cards_are_counted_per_customer(client: TestClient) -> None:
    americano = menu_product(client, CASA, "Americano")
    h = sign_in(client, CASA, "admin", "CasaCafe-Demo-2026")
    customer = enrol(client, h, f"Canjea {uuid.uuid4().hex[:6]}")["customer"]

    act = client.get(f"{CASA}/pos/customers/{customer['id']}/activity").json()
    assert act["rewards_redeemed"] == 0 and act["last_reward_at"] is None

    def sell_otay(quantity: int, redeem: bool = False) -> dict:
        # Otay sees few test sales, so this customer stays in its top list.
        r = client.post(
            f"{CASA}/pos/orders",
            json={
                "branch_code": "otay",
                "items": [{"product_id": americano["id"], "quantity": quantity}],
                "payment": {"method": "CASH"},
                "customer_id": customer["id"],
                "redeem_reward": redeem,
            },
            headers={**h, **key()},
        )
        assert r.status_code == 201, r.text
        return r.json()

    sell_otay(20)  # well past a full card
    assert sell_otay(1, redeem=True)["reward_redeemed"]

    act = client.get(f"{CASA}/pos/customers/{customer['id']}/activity").json()
    assert act["rewards_redeemed"] == 1 and act["last_reward_at"]

    report = client.get(f"{CASA}/reports/customers", params={"branch": "otay"}).json()
    row = find(report["top"], customer["id"])
    assert row is not None
    assert row["rewards_in_period"] == 1 and row["rewards_redeemed"] == 1
    assert report["summary"]["rewards_redeemed"] >= 1
