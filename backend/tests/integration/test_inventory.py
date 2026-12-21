"""Basic inventory through the API: supplies, receipts, waste, counts."""

from __future__ import annotations

import uuid
from collections.abc import Iterator
from decimal import Decimal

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


def owner(c: TestClient) -> dict[str, str]:
    return sign_in(c, CASA, "admin", "CasaCafe-Demo-2026")


def new_supply(c: TestClient, h: dict, unit: str = "g", min_stock: str = "100") -> str:
    name = f"Insumo {uuid.uuid4().hex[:6]}"
    r = c.post(
        f"{CASA}/inventory/supplies",
        json={"name": name, "unit": unit, "min_stock": min_stock},
        headers=h,
    )
    assert r.status_code == 201, r.text
    return r.json()["id"]


def stock_of(c: TestClient, h: dict, sid: str, branch: str = "centro") -> dict:
    view = c.get(f"{CASA}/inventory", params={"branch": branch}, headers=h).json()
    return next(x for x in view["supplies"] if x["id"] == sid)


def move(c: TestClient, h: dict, sid: str, kind: str, qty: str, **extra: object):
    body = {"branch_code": "centro", "supply_id": sid, "kind": kind, "quantity": qty, **extra}
    return c.post(f"{CASA}/inventory/movements", json=body, headers={**h, **key()})


def test_demo_supplies_have_opening_stock(client: TestClient) -> None:
    h = owner(client)
    view = client.get(f"{CASA}/inventory", params={"branch": "centro"}, headers=h).json()
    beans = next(x for x in view["supplies"] if x["name"] == "Café en grano")
    assert Decimal(beans["stock"]) > 0 and beans["unit"] == "g"


def test_receipt_waste_and_count_move_the_stock(client: TestClient) -> None:
    h = owner(client)
    sid = new_supply(client, h, unit="ml", min_stock="500")
    assert Decimal(stock_of(client, h, sid)["stock"]) == 0

    r = move(client, h, sid, "RECEIPT", "1000", unit_cost_minor=3)
    assert r.status_code == 201, r.text
    assert Decimal(stock_of(client, h, sid)["stock"]) == 1000
    assert stock_of(client, h, sid)["last_cost_minor"] == 3

    assert move(client, h, sid, "WASTE", "100").status_code == 422  # reason required
    r = move(client, h, sid, "WASTE", "250.5", reason="Se cortó")
    assert r.status_code == 201, r.text
    assert Decimal(r.json()["quantity_delta"]) == Decimal("-250.5")
    assert move(client, h, sid, "WASTE", "5000", reason="x").status_code == 422  # too much

    r = move(client, h, sid, "COUNT", "700")
    assert r.status_code == 201
    assert Decimal(r.json()["quantity_delta"]) == Decimal("-49.5")
    row = stock_of(client, h, sid)
    assert Decimal(row["stock"]) == 700 and not row["is_low"]
    move(client, h, sid, "COUNT", "400")
    assert stock_of(client, h, sid)["is_low"]

    # Other branch is untouched.
    assert Decimal(stock_of(client, h, sid, branch="otay")["stock"]) == 0


def test_movements_are_idempotent(client: TestClient) -> None:
    h = owner(client)
    sid = new_supply(client, h)
    k = key()
    body = {"branch_code": "centro", "supply_id": sid, "kind": "RECEIPT", "quantity": "10"}
    first = client.post(f"{CASA}/inventory/movements", json=body, headers={**h, **k})
    again = client.post(f"{CASA}/inventory/movements", json=body, headers={**h, **k})
    assert first.status_code == 201 and again.status_code == 200
    assert again.headers["Idempotent-Replayed"] == "true"
    assert Decimal(stock_of(client, h, sid)["stock"]) == 10
    other = client.post(
        f"{CASA}/inventory/movements", json={**body, "quantity": "11"}, headers={**h, **k}
    )
    assert other.status_code == 422
    no_key = client.post(f"{CASA}/inventory/movements", json=body, headers=h)
    assert no_key.status_code == 400


def test_supply_crud_and_permissions(client: TestClient) -> None:
    h = owner(client)
    sid = new_supply(client, h)
    row = stock_of(client, h, sid)
    r = client.patch(
        f"{CASA}/inventory/supplies/{sid}",
        json={"version": row["version"], "min_stock": "50"},
        headers=h,
    )
    assert r.status_code == 204
    stale = client.patch(
        f"{CASA}/inventory/supplies/{sid}",
        json={"version": row["version"], "min_stock": "60"},
        headers=h,
    )
    assert stale.status_code == 409
    dup = client.post(
        f"{CASA}/inventory/supplies",
        json={"name": row["name"].upper(), "unit": "g"},
        headers=h,
    )
    assert dup.status_code == 409
    bad = client.post(f"{CASA}/inventory/supplies", json={"name": "X", "unit": "litros"}, headers=h)
    assert bad.status_code == 422
    assert client.post(f"{CASA}/inventory/supplies/{sid}/archive", headers=h).status_code == 204
    view = client.get(f"{CASA}/inventory", params={"branch": "centro"}, headers=h).json()
    assert sid not in [x["id"] for x in view["supplies"]]

    hb = sign_in(client, CASA, "barista", "Barista-Demo-2026")
    assert (
        client.get(f"{CASA}/inventory", params={"branch": "centro"}, headers=hb).status_code == 200
    )
    r = client.post(f"{CASA}/inventory/supplies", json={"name": "Barista", "unit": "g"}, headers=hb)
    assert r.status_code == 403
    hc = sign_in(client, CASA, "cajero", "Cajero-Demo-2026")
    assert (
        client.get(f"{CASA}/inventory", params={"branch": "centro"}, headers=hc).status_code == 403
    )


def test_supplies_of_another_cafeteria_are_invisible(client: TestClient) -> None:
    h = owner(client)
    sid = new_supply(client, h)
    h2 = sign_in(client, ORIGEN, "admin", "CafeOrigen-Demo-2026")
    view = client.get(f"{ORIGEN}/inventory", params={"branch": "principal"}, headers=h2).json()
    assert sid not in [x["id"] for x in view["supplies"]]
    r = client.post(
        f"{ORIGEN}/inventory/movements",
        json={"branch_code": "principal", "supply_id": sid, "kind": "RECEIPT", "quantity": "5"},
        headers={**h2, **key()},
    )
    assert r.status_code == 404


def test_movement_ledger_is_append_only(client: TestClient, app_engine: Engine) -> None:
    h = owner(client)
    sid = new_supply(client, h)
    move(client, h, sid, "RECEIPT", "5")
    with tenant_tx(DbContext(scope=Scope.PLATFORM), app_engine) as s:
        tid = s.execute(text("SELECT id FROM kafium.tenants WHERE slug = 'casacafe'")).scalar_one()
    ctx = DbContext(scope=Scope.TENANT, tenant_id=tid)
    for stmt in (
        "UPDATE kafium.inventory_movements SET quantity_delta = 999",
        "DELETE FROM kafium.inventory_movements",
    ):
        with pytest.raises(sqlalchemy.exc.DBAPIError):
            with tenant_tx(ctx, app_engine) as s:
                s.execute(text(stmt))
