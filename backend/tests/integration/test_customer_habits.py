"""When a customer usually comes: weekday, part of day and orders per month."""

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
from tests.integration.test_modifiers import CASA, ORIGEN, menu_product, sell, sign_in


@pytest.fixture
def client(app_engine: Engine) -> Iterator[TestClient]:
    with TestClient(create_app()) as c:
        yield c


def test_habits_show_the_usual_day_and_time(
    client: TestClient, settings: Settings, prepared_db: str
) -> None:
    concha = menu_product(client, CASA, "Concha")
    h = sign_in(client, CASA, "admin", "CasaCafe-Demo-2026")
    customer = enrol(client, h, f"Hábitos {uuid.uuid4().hex[:6]}")["customer"]
    url = f"{CASA}/orders/customer-habits/{customer['id']}"

    empty = client.get(url).json()
    assert empty["orders"] == 0 and empty["by_month"] == []
    assert empty["top_weekday"] is None and empty["top_daypart"] is None

    ids = [
        sell(
            client, h, [{"product_id": concha["id"], "quantity": 1}], customer_id=customer["id"]
        ).json()["id"]
        for _ in range(4)
    ]
    # Test-only (superuser connection to the test DB): three Saturday mornings
    # (2026-12-05, 12 and 19 at 9:30 in Tijuana) and one Tuesday evening.
    when = [
        "2026-12-05 09:30",
        "2026-12-12 09:30",
        "2026-12-19 09:30",
        "2026-11-17 19:15",
    ]
    with psycopg.connect(
        to_psycopg_url(settings.admin_database_url(prepared_db)), autocommit=True
    ) as conn:
        for oid, at in zip(ids, when, strict=True):
            conn.execute(
                "UPDATE kafium.orders SET placed_at = "
                "(%s::timestamp AT TIME ZONE "
                "(SELECT time_zone FROM kafium.tenant_settings s "
                "WHERE s.tenant_id = orders.tenant_id)) WHERE id = %s",
                (at, oid),
            )

    habits = client.get(url).json()
    assert habits["orders"] == 4
    assert habits["spent_minor"] == 4 * concha["price_minor"]
    assert habits["rewards_redeemed"] == 0 and habits["last_reward_at"] is None
    assert habits["by_weekday"] == [0, 1, 0, 0, 0, 3, 0]
    assert habits["by_daypart"] == {"morning": 3, "afternoon": 0, "evening": 1}
    assert habits["top_weekday"] == 5 and habits["top_daypart"] == "morning"
    months = dict((m, n) for m, n in habits["by_month"])
    assert len(habits["by_month"]) == 12 and habits["by_month"][-1][0] == "2026-12"
    assert months["2026-12"] == 3 and months["2026-11"] == 1

    assert habits["years"] == [2026] and habits["year"] is None

    # One year at a time: months are January to December of that year.
    y2026 = client.get(url, params={"year": 2026}).json()
    assert y2026["orders"] == 4 and y2026["year"] == 2026
    assert y2026["by_month"][0][0] == "2026-01"
    assert dict((m, n) for m, n in y2026["by_month"])["2026-12"] == 3
    y2025 = client.get(url, params={"year": 2025}).json()
    assert y2025["orders"] == 0 and y2025["spent_minor"] == 0 and y2025["years"] == [2026]

    # The POS panel gets the one-line summary.
    sign_in(client, CASA, "cajero", "Cajero-Demo-2026")
    act = client.get(f"{CASA}/pos/customers/{customer['id']}/activity").json()
    assert act["usual_weekday"] == 5 and act["usual_daypart"] == "morning"
    # A cashier (customers.read) sees the habits too.
    assert client.get(url).status_code == 200


def test_habits_are_private_and_per_cafeteria(client: TestClient) -> None:
    h = sign_in(client, CASA, "cajero", "Cajero-Demo-2026")
    customer = enrol(client, h, "Hábitos Aislado")["customer"]

    sign_in(client, ORIGEN, "admin", "CafeOrigen-Demo-2026")
    r = client.get(f"{ORIGEN}/orders/customer-habits/{customer['id']}")
    assert r.status_code == 404 and r.json()["code"] == "customers.not_found"

    sign_in(client, CASA, "barista", "Barista-Demo-2026")
    assert client.get(f"{CASA}/orders/customer-habits/{customer['id']}").status_code == 403
