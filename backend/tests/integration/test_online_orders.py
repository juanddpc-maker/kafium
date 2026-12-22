"""Orders from the customer's link: placed anonymously, paid at the counter."""

from __future__ import annotations

import uuid
from collections.abc import Iterator
from datetime import UTC, datetime, timedelta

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


def set_online(c: TestClient, prefix: str, user: str, password: str, on: bool) -> None:
    h = sign_in(c, prefix, user, password)
    r = c.put(f"{prefix}/settings/online-ordering", json={"enabled": on}, headers=h)
    assert r.status_code == 200, r.text
    assert r.json()["online_ordering_enabled"] is on
    c.cookies.clear()


def concha(c: TestClient, prefix: str = CASA) -> str:
    menu = c.get(f"{prefix}/public/menu").json()
    return next(
        p["id"]
        for cat in menu["categories"]
        for p in cat["products"]
        if p["name"]["es-MX"] == "Concha"
    )


def order(pid: str, **extra: object) -> dict:
    return {
        "branch_code": "centro",
        "customer_label": "Lupita",
        "items": [{"product_id": pid, "quantity": 2}],
        **extra,
    }


def test_customer_orders_from_the_link_and_pays_at_pickup(client: TestClient) -> None:
    set_online(client, CASA, "admin", "CasaCafe-Demo-2026", True)
    status = client.get(f"{CASA}/public/orders/status").json()
    assert status["enabled"] and {"code": "centro", "name": "Centro"} in status["branches"]

    pid = concha(client)
    k = key()
    # The client can't set a price or a total: unknown fields are refused.
    bad = client.post(f"{CASA}/public/orders", json={**order(pid), "total_minor": 1}, headers=k)
    assert bad.status_code == 422
    assert client.post(f"{CASA}/public/orders", json=order(pid)).status_code == 400  # no key
    r = client.post(f"{CASA}/public/orders", json=order(pid), headers=k)
    assert r.status_code == 201, r.text
    placed = r.json()
    # A retry gives the same order and the same tracking link.
    again = client.post(f"{CASA}/public/orders", json=order(pid), headers=k).json()
    assert again == placed
    token = placed["tracking_token"]

    tracked = client.get(f"{CASA}/public/orders/track/{token}").json()
    assert tracked["number"] == placed["number"]
    assert tracked["payment_status"] == "UNPAID" and tracked["fulfillment_status"] == "PENDING"
    assert tracked["total_minor"] == 2 * 2800  # priced by the API
    assert client.get(f"{CASA}/public/orders/track/{'x' * 40}").status_code == 404
    # The link of one cafeteria means nothing in another.
    assert client.get(f"{ORIGEN}/public/orders/track/{token}").status_code == 404

    # It is not a sale until it is paid.
    ho = sign_in(client, CASA, "admin", "CasaCafe-Demo-2026")
    before = client.get(f"{CASA}/sales/today", headers=ho).json()

    # The kitchen sees it, but can't hand it over before it is charged.
    hb = sign_in(client, CASA, "barista", "Barista-Demo-2026")
    queue = client.get(f"{CASA}/kitchen/orders", params={"branch": "centro"}, headers=hb).json()
    mine = next(o for o in queue if o["number"] == placed["number"] and o["source"] == "ONLINE")
    for to in ("PREPARING", "READY"):
        mine = client.post(
            f"{CASA}/kitchen/orders/{mine['id']}/status",
            json={"to": to, "version": mine["version"]},
            headers=hb,
        ).json()
    blocked = client.post(
        f"{CASA}/kitchen/orders/{mine['id']}/status",
        json={"to": "COMPLETED", "version": mine["version"]},
        headers=hb,
    )
    assert blocked.status_code == 409 and blocked.json()["code"] == "orders.unpaid"
    assert client.get(f"{CASA}/public/orders/track/{token}").json()["fulfillment_status"] == "READY"

    # The cashier charges it at pickup (cash, with change).
    hc = sign_in(client, CASA, "cajero", "Cajero-Demo-2026")
    waiting = client.get(f"{CASA}/pos/online-orders", params={"branch": "centro"}, headers=hc)
    assert mine["id"] in {o["id"] for o in waiting.json()}
    charge_key = key()
    body = {"payment": {"method": "CASH", "tendered_minor": 10000}, "version": mine["version"]}
    paid = client.post(
        f"{CASA}/pos/orders/{mine['id']}/charge", json=body, headers={**hc, **charge_key}
    )
    assert paid.status_code == 200, paid.text
    assert paid.json()["payment"]["change_minor"] == 10000 - 5600
    replay = client.post(
        f"{CASA}/pos/orders/{mine['id']}/charge", json=body, headers={**hc, **charge_key}
    )
    assert replay.status_code == 200  # same key: same charge, not a second payment
    twice = client.post(
        f"{CASA}/pos/orders/{mine['id']}/charge",
        json={**body, "version": paid.json()["version"]},
        headers={**hc, **key()},
    )
    assert twice.status_code == 409 and twice.json()["code"] == "orders.already_paid"
    waiting = client.get(f"{CASA}/pos/online-orders", params={"branch": "centro"}, headers=hc)
    assert mine["id"] not in {o["id"] for o in waiting.json()}

    ho = sign_in(client, CASA, "admin", "CasaCafe-Demo-2026")
    after = client.get(f"{CASA}/sales/today", headers=ho).json()
    assert after["sales_minor"] - before["sales_minor"] == 5600

    hb = sign_in(client, CASA, "barista", "Barista-Demo-2026")
    done = client.post(
        f"{CASA}/kitchen/orders/{mine['id']}/status",
        json={"to": "COMPLETED", "version": paid.json()["version"]},
        headers=hb,
    )
    assert done.status_code == 200, done.text
    tracked = client.get(f"{CASA}/public/orders/track/{token}").json()
    assert tracked["payment_status"] == "PAID" and tracked["fulfillment_status"] == "COMPLETED"


def test_online_orders_are_refused_when_off_or_badly_timed(client: TestClient) -> None:
    pid = concha(client)
    set_online(client, CASA, "admin", "CasaCafe-Demo-2026", False)
    r = client.post(f"{CASA}/public/orders", json=order(pid), headers=key())
    assert r.status_code == 409 and r.json()["code"] == "online.disabled"
    set_online(client, CASA, "admin", "CasaCafe-Demo-2026", True)
    soon = (datetime.now(UTC) + timedelta(minutes=1)).isoformat()
    r = client.post(f"{CASA}/public/orders", json=order(pid, pickup_at=soon), headers=key())
    assert r.status_code == 422 and r.json()["code"] == "online.pickup_invalid"
    later = (datetime.now(UTC) + timedelta(hours=2)).isoformat()
    r = client.post(f"{CASA}/public/orders", json=order(pid, pickup_at=later), headers=key())
    assert r.status_code == 201, r.text
    # A name is required: it is how the order is picked up.
    r = client.post(
        f"{CASA}/public/orders", json={**order(pid), "customer_label": "  "}, headers=key()
    )
    assert r.status_code == 422
    # Another cafeteria's product can't be ordered here.
    menu = client.get(f"{ORIGEN}/public/menu").json()
    other = next(p["id"] for cat in menu["categories"] for p in cat["products"])
    r = client.post(f"{CASA}/public/orders", json=order(other), headers=key())
    assert r.status_code == 422


def test_unpaid_online_order_can_be_cancelled_but_not_a_paid_sale(client: TestClient) -> None:
    set_online(client, CASA, "admin", "CasaCafe-Demo-2026", True)
    pid = concha(client)
    placed = client.post(f"{CASA}/public/orders", json=order(pid), headers=key()).json()
    hc = sign_in(client, CASA, "cajero", "Cajero-Demo-2026")
    waiting = client.get(f"{CASA}/pos/online-orders", params={"branch": "centro"}, headers=hc)
    mine = next(o for o in waiting.json() if o["number"] == placed["number"])
    r = client.post(
        f"{CASA}/pos/orders/{mine['id']}/cancel", json={"version": mine["version"]}, headers=hc
    )
    assert r.status_code == 200, r.text
    assert r.json()["order_status"] == "CANCELLED"
    tracked = client.get(f"{CASA}/public/orders/track/{placed['tracking_token']}").json()
    assert tracked["order_status"] == "CANCELLED"
    # A POS sale (paid) can't be cancelled this way.
    sale = client.post(
        f"{CASA}/pos/orders",
        json={
            "branch_code": "centro",
            "items": [{"product_id": pid, "quantity": 1}],
            "payment": {"method": "CASH"},
        },
        headers={**hc, **key()},
    ).json()
    r = client.post(
        f"{CASA}/pos/orders/{sale['id']}/cancel", json={"version": sale["version"]}, headers=hc
    )
    assert r.status_code == 409
    # A barista can't charge or cancel.
    hb = sign_in(client, CASA, "barista", "Barista-Demo-2026")
    assert (
        client.get(f"{CASA}/pos/online-orders", params={"branch": "centro"}, headers=hb).status_code
        == 403
    )
