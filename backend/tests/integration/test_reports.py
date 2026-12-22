"""Reports and corte de caja through the API."""

from __future__ import annotations

import uuid
from collections.abc import Iterator

import pytest
import sqlalchemy.exc
from fastapi.testclient import TestClient
from sqlalchemy import Engine, text

from app.core.db import DbContext, Scope, tenant_tx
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


def product(c: TestClient, name: str) -> str:
    menu = c.get(f"{CASA}/public/menu").json()
    return next(
        p["id"] for cat in menu["categories"] for p in cat["products"] if p["name"]["es-MX"] == name
    )


def sell(c: TestClient, h: dict, name: str, method: str, branch: str = "otay") -> dict:
    payment = {"method": method} if method == "CARD" else {"method": "CASH"}
    r = c.post(
        f"{CASA}/pos/orders",
        json={
            "branch_code": branch,
            "items": [{"product_id": product(c, name), "quantity": 1}],
            "payment": payment,
        },
        headers={**h, **key()},
    )
    assert r.status_code == 201, r.text
    return r.json()


def test_sales_report_counts_new_sales(client: TestClient) -> None:
    h = sign_in(client, CASA, "admin", "CasaCafe-Demo-2026")
    before = client.get(f"{CASA}/reports/sales", params={"branch": "otay"}, headers=h).json()
    sell(client, h, "Concha", "CASH")
    sell(client, h, "Concha", "CARD")
    after = client.get(f"{CASA}/reports/sales", params={"branch": "otay"}, headers=h).json()
    assert after["totals"]["orders"] == before["totals"]["orders"] + 2
    assert after["totals"]["sales_minor"] == before["totals"]["sales_minor"] + 5600
    assert len(after["by_day"]) == 7  # default: the last 7 days, gaps filled with zeros
    today = after["by_day"][-1]
    assert today["date"] == after["date_to"] and today["orders"] >= 2
    concha = next(p for p in after["by_product"] if p["name"]["es-MX"] == "Concha")
    assert concha["quantity"] >= 2
    methods = {m["method"] for m in after["by_method"]}
    assert {"CASH", "CARD"} <= methods


def test_report_validates_range_and_permission(client: TestClient) -> None:
    h = sign_in(client, CASA, "admin", "CasaCafe-Demo-2026")
    url = f"{CASA}/reports/sales"
    assert (
        client.get(url, params={"from": "2026-12-10", "to": "2026-12-01"}, headers=h).status_code
        == 422
    )
    assert (
        client.get(url, params={"from": "2024-01-01", "to": "2026-12-01"}, headers=h).status_code
        == 422
    )
    assert client.get(url, params={"branch": "nope"}, headers=h).status_code == 422
    hc = sign_in(client, CASA, "cajero", "Cajero-Demo-2026")
    assert client.get(url, headers=hc).status_code == 403


def test_reports_are_per_cafeteria(client: TestClient) -> None:
    h = sign_in(client, ORIGEN, "admin", "CafeOrigen-Demo-2026")
    report = client.get(f"{ORIGEN}/reports/sales", headers=h).json()
    names = {p["name"]["es-MX"] for p in report["by_product"]}
    assert "Concha" not in names  # a Casa Café product
    assert (
        client.get(f"{ORIGEN}/reports/sales", params={"branch": "otay"}, headers=h).status_code
        == 422
    )


def _close_if_open(c: TestClient, h: dict) -> None:
    view = c.get(f"{CASA}/cash", params={"branch": "otay"}, headers=h).json()
    if view["open"]:
        c.post(
            f"{CASA}/cash/{view['open']['id']}/close",
            json={"counted_minor": 0},
            headers={**h, **key()},
        )


def test_cash_close_counts_cash_and_freezes_the_result(client: TestClient) -> None:
    h = sign_in(client, CASA, "cajero", "Cajero-Demo-2026")
    _close_if_open(client, h)

    open_key = key()
    r = client.post(
        f"{CASA}/cash/open",
        json={"branch_code": "otay", "opening_float_minor": 50000},
        headers={**h, **open_key},
    )
    assert r.status_code == 201, r.text
    session = r.json()
    # A retry with the same key gives the same drawer; a new key is refused.
    again = client.post(
        f"{CASA}/cash/open",
        json={"branch_code": "otay", "opening_float_minor": 50000},
        headers={**h, **open_key},
    )
    assert again.json()["id"] == session["id"]
    other = client.post(
        f"{CASA}/cash/open",
        json={"branch_code": "otay", "opening_float_minor": 0},
        headers={**h, **key()},
    )
    assert other.status_code == 409

    sell(client, h, "Concha", "CASH")  # 28.00 cash
    sell(client, h, "Croissant", "CARD")  # 42.00 card
    live = client.get(f"{CASA}/cash", params={"branch": "otay"}, headers=h).json()["open"]
    assert live["cash_sales_minor"] == 2800 and live["card_sales_minor"] == 4200
    assert live["expected_minor"] == 52800

    close_key = key()
    r = client.post(
        f"{CASA}/cash/{session['id']}/close",
        json={"counted_minor": 52500, "note": "  faltaron 3 pesos "},
        headers={**h, **close_key},
    )
    assert r.status_code == 200, r.text
    closed = r.json()
    assert closed["status"] == "CLOSED"
    assert closed["expected_minor"] == 52800 and closed["difference_minor"] == -300
    assert closed["note"] == "faltaron 3 pesos"
    replay = client.post(
        f"{CASA}/cash/{session['id']}/close",
        json={"counted_minor": 52500},
        headers={**h, **close_key},
    )
    assert replay.status_code == 200 and replay.json()["difference_minor"] == -300
    twice = client.post(
        f"{CASA}/cash/{session['id']}/close",
        json={"counted_minor": 1},
        headers={**h, **key()},
    )
    assert twice.status_code == 409

    # Sales after the close don't change the frozen numbers.
    sell(client, h, "Concha", "CASH")
    recent = client.get(f"{CASA}/cash", params={"branch": "otay"}, headers=h).json()["recent"]
    assert next(x for x in recent if x["id"] == session["id"])["cash_sales_minor"] == 2800


def test_cash_needs_a_key_and_the_permission(client: TestClient) -> None:
    h = sign_in(client, CASA, "cajero", "Cajero-Demo-2026")
    r = client.post(
        f"{CASA}/cash/open", json={"branch_code": "otay", "opening_float_minor": 0}, headers=h
    )
    assert r.status_code == 400
    hb = sign_in(client, CASA, "barista", "Barista-Demo-2026")
    assert client.get(f"{CASA}/cash", params={"branch": "otay"}, headers=hb).status_code == 403


def test_another_cafeteria_cannot_close_the_drawer(client: TestClient) -> None:
    h = sign_in(client, CASA, "cajero", "Cajero-Demo-2026")
    _close_if_open(client, h)
    session = client.post(
        f"{CASA}/cash/open",
        json={"branch_code": "otay", "opening_float_minor": 100},
        headers={**h, **key()},
    ).json()
    h2 = sign_in(client, ORIGEN, "admin", "CafeOrigen-Demo-2026")
    r = client.post(
        f"{ORIGEN}/cash/{session['id']}/close",
        json={"counted_minor": 0},
        headers={**h2, **key()},
    )
    assert r.status_code == 404
    h = sign_in(client, CASA, "cajero", "Cajero-Demo-2026")
    _close_if_open(client, h)


def test_closed_sessions_are_final(app_engine: Engine) -> None:
    with tenant_tx(DbContext(scope=Scope.PLATFORM), app_engine) as s:
        tid = s.execute(text("SELECT id FROM kafium.tenants WHERE slug = 'casacafe'")).scalar_one()
    ctx = DbContext(scope=Scope.TENANT, tenant_id=tid)
    with tenant_tx(ctx, app_engine) as s:
        closed = s.execute(
            text("SELECT count(*) FROM kafium.cash_sessions WHERE status = 'CLOSED'")
        ).scalar_one()
    assert closed > 0
    for stmt in (
        "UPDATE kafium.cash_sessions SET counted_minor = 0 WHERE status = 'CLOSED'",
        "DELETE FROM kafium.cash_sessions",
    ):
        with pytest.raises(sqlalchemy.exc.DBAPIError):
            with tenant_tx(ctx, app_engine) as s:
                s.execute(text(stmt))


def test_past_cortes_are_listed_with_their_orders(client: TestClient) -> None:
    h = sign_in(client, CASA, "cajero", "Cajero-Demo-2026")
    _close_if_open(client, h)
    session = client.post(
        f"{CASA}/cash/open",
        json={"branch_code": "otay", "opening_float_minor": 10000},
        headers={**h, **key()},
    ).json()
    order = sell(client, h, "Concha", "CASH")  # 28.00 cash
    client.post(
        f"{CASA}/cash/{session['id']}/close",
        json={"counted_minor": 12900, "note": "sobró un peso"},
        headers={**h, **key()},
    )
    # The cashier can't browse the history; the owner can.
    assert client.get(f"{CASA}/reports/cash-sessions", headers=h).status_code == 403
    ho = sign_in(client, CASA, "admin", "CasaCafe-Demo-2026")
    hist = client.get(f"{CASA}/reports/cash-sessions", params={"branch": "otay"}, headers=ho)
    assert hist.status_code == 200, hist.text
    row = next(x for x in hist.json()["sessions"] if x["id"] == session["id"])
    assert row["difference_minor"] == 100 and row["note"] == "sobró un peso"
    diffs = client.get(
        f"{CASA}/reports/cash-sessions", params={"only_diff": "true"}, headers=ho
    ).json()["sessions"]
    assert all(x["difference_minor"] != 0 for x in diffs)
    assert session["id"] in {x["id"] for x in diffs}
    old = client.get(
        f"{CASA}/reports/cash-sessions",
        params={"from": "2025-01-01", "to": "2025-12-31"},
        headers=ho,
    ).json()
    assert session["id"] not in {x["id"] for x in old["sessions"]}
    too_long = client.get(
        f"{CASA}/reports/cash-sessions",
        params={"from": "2024-01-01", "to": "2025-12-31"},
        headers=ho,
    )
    assert too_long.status_code == 422
    detail = client.get(f"{CASA}/reports/cash-sessions/{session['id']}", headers=ho).json()
    assert detail["session"]["expected_minor"] == 12800
    assert [o["id"] for o in detail["orders"]] == [order["id"]]
    assert detail["orders"][0]["cash_minor"] == 2800
    # Another cafeteria sees neither the list entry nor the detail.
    h2 = sign_in(client, ORIGEN, "admin", "CafeOrigen-Demo-2026")
    other = client.get(f"{ORIGEN}/reports/cash-sessions", headers=h2).json()["sessions"]
    assert session["id"] not in {x["id"] for x in other}
    assert (
        client.get(f"{ORIGEN}/reports/cash-sessions/{session['id']}", headers=h2).status_code == 404
    )


def test_a_manager_corrects_a_closed_corte_without_changing_it(client: TestClient) -> None:
    h = sign_in(client, CASA, "cajero", "Cajero-Demo-2026")
    _close_if_open(client, h)
    session = client.post(
        f"{CASA}/cash/open",
        json={"branch_code": "otay", "opening_float_minor": 10000},
        headers={**h, **key()},
    ).json()
    url = f"{CASA}/reports/cash-sessions/{session['id']}/corrections"
    ho = sign_in(client, CASA, "admin", "CasaCafe-Demo-2026")
    # An open drawer can't be corrected yet.
    r = client.post(url, json={"amount_minor": 300, "reason": "x" * 5}, headers={**ho, **key()})
    assert r.status_code == 409
    h = sign_in(client, CASA, "cajero", "Cajero-Demo-2026")
    client.post(
        f"{CASA}/cash/{session['id']}/close",
        json={"counted_minor": 9700},
        headers={**h, **key()},
    )
    # A cashier can't correct.
    r = client.post(url, json={"amount_minor": 300, "reason": "apareció"}, headers={**h, **key()})
    assert r.status_code == 403

    ho = sign_in(client, CASA, "admin", "CasaCafe-Demo-2026")
    assert (
        client.post(
            url, json={"amount_minor": 300, "reason": "  "}, headers={**ho, **key()}
        ).status_code
        == 422
    )
    assert (
        client.post(url, json={"amount_minor": 300, "reason": "sin llave"}, headers=ho).status_code
        == 400
    )
    k = key()
    r = client.post(
        url,
        json={"amount_minor": 300, "reason": "  Los $3 estaban en el sobre "},
        headers={**ho, **k},
    )
    assert r.status_code == 201, r.text
    detail = r.json()
    assert detail["session"]["difference_minor"] == -300  # the corte itself is unchanged
    assert detail["session"]["adjusted_difference_minor"] == 0
    assert detail["corrections"][0]["reason"] == "Los $3 estaban en el sobre"
    assert detail["corrections"][0]["created_by"]
    # A retry with the same key doesn't add a second correction.
    again = client.post(url, json={"amount_minor": 300, "reason": "otra vez"}, headers={**ho, **k})
    assert len(again.json()["corrections"]) == 1
    hist = client.get(
        f"{CASA}/reports/cash-sessions", params={"only_diff": "true"}, headers=ho
    ).json()
    row = next(x for x in hist["sessions"] if x["id"] == session["id"])
    assert row["corrections_count"] == 1 and row["adjusted_difference_minor"] == 0
    # Another cafeteria can't correct it.
    h2 = sign_in(client, ORIGEN, "admin", "CafeOrigen-Demo-2026")
    r = client.post(
        f"{ORIGEN}/reports/cash-sessions/{session['id']}/corrections",
        json={"amount_minor": 1, "reason": "intruso"},
        headers={**h2, **key()},
    )
    assert r.status_code == 404


def test_cash_corrections_are_append_only(app_engine: Engine) -> None:
    with tenant_tx(DbContext(scope=Scope.PLATFORM), app_engine) as s:
        tid = s.execute(text("SELECT id FROM kafium.tenants WHERE slug = 'casacafe'")).scalar_one()
    ctx = DbContext(scope=Scope.TENANT, tenant_id=tid)
    with tenant_tx(ctx, app_engine) as s:
        assert s.execute(text("SELECT count(*) FROM kafium.cash_corrections")).scalar_one() > 0
    for stmt in (
        "UPDATE kafium.cash_corrections SET amount_minor = 0",
        "DELETE FROM kafium.cash_corrections",
    ):
        with pytest.raises(sqlalchemy.exc.DBAPIError):
            with tenant_tx(ctx, app_engine) as s:
                s.execute(text(stmt))
