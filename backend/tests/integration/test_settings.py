"""Configuración: cafeteria data, colours, branches and staff accounts."""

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
NEW_PASSWORD = "Prueba-Kafium-2026"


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


def owner(c: TestClient) -> dict[str, str]:
    return sign_in(c, CASA, "admin", "CasaCafe-Demo-2026")


def suffix() -> str:
    return uuid.uuid4().hex[:6]


def test_owner_changes_name_tagline_and_colours(client: TestClient) -> None:
    h = owner(client)
    before = client.get(f"{CASA}/settings", headers=h).json()
    body = {
        "version": before["version"],
        "commercial_name": "Casa Café Prueba",
        "tagline_es": "Café de especialidad",
        "tagline_en": None,
        "time_zone": "America/Tijuana",
        "colors": {**before["colors"], "accent": "#aa5500"},
    }
    r = client.put(f"{CASA}/settings", json=body, headers=h)
    assert r.status_code == 200, r.text
    assert r.json()["colors"]["accent"] == "#AA5500"
    profile = client.get(f"{CASA}/public/profile").json()
    assert profile["commercial_name"] == "Casa Café Prueba"
    # Saving again with the old version is a conflict.
    assert client.put(f"{CASA}/settings", json=body, headers=h).status_code == 409
    # Put everything back for the other tests.
    restore = {
        "version": r.json()["version"],
        "commercial_name": before["commercial_name"],
        "tagline_es": before["tagline"].get("es-MX"),
        "tagline_en": before["tagline"].get("en-US"),
        "time_zone": before["time_zone"],
        "colors": before["colors"],
    }
    assert client.put(f"{CASA}/settings", json=restore, headers=h).status_code == 200


def test_settings_validate_input(client: TestClient) -> None:
    h = owner(client)
    cur = client.get(f"{CASA}/settings", headers=h).json()
    base = {
        "version": cur["version"],
        "commercial_name": cur["commercial_name"],
        "time_zone": cur["time_zone"],
        "colors": cur["colors"],
    }
    bad_colour = {**base, "colors": {**cur["colors"], "primary": "red"}}
    assert client.put(f"{CASA}/settings", json=bad_colour, headers=h).status_code == 422
    bad_zone = {**base, "time_zone": "Europe/Madrid"}
    assert client.put(f"{CASA}/settings", json=bad_zone, headers=h).status_code == 422


def test_cashier_cannot_open_settings_or_staff(client: TestClient) -> None:
    h = sign_in(client, CASA, "cajero", "Cajero-Demo-2026")
    assert client.get(f"{CASA}/settings", headers=h).status_code == 403
    assert client.get(f"{CASA}/staff", headers=h).status_code == 403


def test_a_cafeteria_cannot_change_its_slug_or_status(app_engine: Engine) -> None:
    with tenant_tx(DbContext(scope=Scope.PLATFORM), app_engine) as s:
        tid = s.execute(text("SELECT id FROM kafium.tenants WHERE slug = 'casacafe'")).scalar_one()
    ctx = DbContext(scope=Scope.TENANT, tenant_id=tid)
    for stmt in (
        "UPDATE kafium.tenants SET slug = 'otra'",
        "UPDATE kafium.tenants SET status = 'SUSPENDED'",
        "UPDATE kafium.tenants SET legal_name = 'X'",
    ):
        with pytest.raises(sqlalchemy.exc.DBAPIError):
            with tenant_tx(ctx, app_engine) as s:
                s.execute(text(stmt))
    # And it only ever sees (and renames) itself.
    with tenant_tx(ctx, app_engine) as s:
        changed = s.execute(
            text("UPDATE kafium.tenants SET commercial_name = commercial_name")
        ).rowcount
    assert changed == 1


def test_branches_are_added_closed_and_hidden_from_customers(client: TestClient) -> None:
    h = owner(client)
    code = f"test-{suffix()}"  # other tests ignore test-* branches
    body = {"code": code, "name": "Sucursal Prueba", "time_zone": "America/Tijuana"}
    r = client.post(f"{CASA}/settings/branches", json=body, headers=h)
    assert r.status_code == 201, r.text
    assert client.post(f"{CASA}/settings/branches", json=body, headers=h).status_code == 409
    codes = [b["code"] for b in client.get(f"{CASA}/public/profile").json()["branches"]]
    assert code in codes
    branch = next(
        b for b in client.get(f"{CASA}/settings/branches", headers=h).json() if b["code"] == code
    )
    r = client.patch(
        f"{CASA}/settings/branches/{branch['id']}",
        json={"version": branch["version"], "is_active": False},
        headers=h,
    )
    assert r.status_code == 204, r.text
    codes = [b["code"] for b in client.get(f"{CASA}/public/profile").json()["branches"]]
    assert code not in codes
    bad = {**body, "code": "Con Espacios"}
    assert client.post(f"{CASA}/settings/branches", json=bad, headers=h).status_code == 422


def test_the_last_open_branch_stays_open(client: TestClient) -> None:
    h = sign_in(client, ORIGEN, "admin", "CafeOrigen-Demo-2026")
    open_branches = [
        b for b in client.get(f"{ORIGEN}/settings/branches", headers=h).json() if b["is_active"]
    ]
    if len(open_branches) != 1:
        pytest.skip("Café Origen has more than one open branch in this database")
    b = open_branches[0]
    r = client.patch(
        f"{ORIGEN}/settings/branches/{b['id']}",
        json={"version": b["version"], "is_active": False},
        headers=h,
    )
    assert r.status_code == 422
    assert r.json()["code"] == "settings.last_branch"


def test_branches_of_another_cafeteria_are_not_found(client: TestClient) -> None:
    h = owner(client)
    casa_branch = client.get(f"{CASA}/settings/branches", headers=h).json()[0]
    h2 = sign_in(client, ORIGEN, "admin", "CafeOrigen-Demo-2026")
    r = client.patch(
        f"{ORIGEN}/settings/branches/{casa_branch['id']}",
        json={"version": casa_branch["version"], "name": "Hackeada"},
        headers=h2,
    )
    assert r.status_code == 404


def test_owner_creates_a_cashier_who_can_sign_in(client: TestClient) -> None:
    h = owner(client)
    username = f"caja{suffix()}"
    body = {
        "username": username,
        "display_name": "Caja Prueba",
        "role": "cashier",
        "password": NEW_PASSWORD,
    }
    r = client.post(f"{CASA}/staff", json=body, headers=h)
    assert r.status_code == 201, r.text
    assert client.post(f"{CASA}/staff", json=body, headers=h).status_code == 409
    weak = {**body, "username": f"x{suffix()}", "password": "corta"}
    assert client.post(f"{CASA}/staff", json=weak, headers=h).status_code == 422
    listed = client.get(f"{CASA}/staff", headers=h).json()
    assert "password" not in str(listed).lower()
    me = next(s for s in listed["staff"] if s["username"] == username)
    assert me["role"] == "cashier" and me["is_active"]
    sign_in(client, CASA, username, NEW_PASSWORD)
    # Same username in the other cafeteria is a different, non-existent account.
    r = client.post(
        f"{ORIGEN}/auth/login",
        json={"username": username, "password": NEW_PASSWORD},
        headers=ORIGIN,
    )
    assert r.status_code == 401


def test_disabling_or_resetting_ends_the_persons_sessions(client: TestClient) -> None:
    h = owner(client)
    username = f"barra{suffix()}"
    body = {
        "username": username,
        "display_name": "Barra Prueba",
        "role": "barista",
        "password": NEW_PASSWORD,
    }
    sid = client.post(f"{CASA}/staff", json=body, headers=h).json()["id"]

    # Their own session works…
    sign_in(client, CASA, username, NEW_PASSWORD)
    assert client.get(f"{CASA}/auth/me").status_code == 200
    staff_cookies = dict(client.cookies)

    # …until the owner resets the password.
    h = owner(client)
    new = {"password": "Otra-Clave-Segura-2026"}
    assert client.post(f"{CASA}/staff/{sid}/password", json=new, headers=h).status_code == 204
    client.cookies.clear()
    for k, v in staff_cookies.items():
        client.cookies.set(k, v)
    assert client.get(f"{CASA}/auth/me").status_code == 401
    sign_in(client, CASA, username, new["password"])

    # Disabled: can't sign in any more.
    h = owner(client)
    r = client.patch(f"{CASA}/staff/{sid}", json={"is_active": False}, headers=h)
    assert r.status_code == 204, r.text
    r = client.post(
        f"{CASA}/auth/login",
        json={"username": username, "password": new["password"]},
        headers=ORIGIN,
    )
    assert r.status_code == 401


def test_owner_rules(client: TestClient) -> None:
    h = owner(client)
    me = next(s for s in client.get(f"{CASA}/staff", headers=h).json()["staff"] if s["is_me"])
    # Nobody disables themselves or changes their own role.
    r = client.patch(f"{CASA}/staff/{me['id']}", json={"is_active": False}, headers=h)
    assert r.status_code == 422 and r.json()["code"] == "staff.not_yourself"
    r = client.patch(f"{CASA}/staff/{me['id']}", json={"role": "cashier"}, headers=h)
    assert r.status_code == 422

    # An administrator can't create owners or touch the owner.
    username = f"adm{suffix()}"
    body = {
        "username": username,
        "display_name": "Admin Prueba",
        "role": "administrator",
        "password": NEW_PASSWORD,
    }
    assert client.post(f"{CASA}/staff", json=body, headers=h).status_code == 201
    ha = sign_in(client, CASA, username, NEW_PASSWORD)
    as_owner = {**body, "username": f"own{suffix()}", "role": "owner"}
    r = client.post(f"{CASA}/staff", json=as_owner, headers=ha)
    assert r.status_code == 403 and r.json()["code"] == "staff.owner_only"
    r = client.patch(f"{CASA}/staff/{me['id']}", json={"is_active": False}, headers=ha)
    assert r.status_code == 403
    r = client.post(
        f"{CASA}/staff/{me['id']}/password", json={"password": NEW_PASSWORD}, headers=ha
    )
    assert r.status_code == 403
    r = client.post(
        f"{CASA}/staff", json={**body, "username": f"z{suffix()}", "role": "nope"}, headers=ha
    )
    assert r.status_code == 422


def test_staff_of_another_cafeteria_is_not_found(client: TestClient) -> None:
    h = owner(client)
    someone = client.get(f"{CASA}/staff", headers=h).json()["staff"][0]
    h2 = sign_in(client, ORIGEN, "admin", "CafeOrigen-Demo-2026")
    r = client.patch(f"{ORIGEN}/staff/{someone['id']}", json={"is_active": False}, headers=h2)
    assert r.status_code == 404
    names = [s["username"] for s in client.get(f"{ORIGEN}/staff", headers=h2).json()["staff"]]
    assert "cajero" not in names


def test_a_branch_keeps_its_address_phone_and_map_pin(client: TestClient) -> None:
    h = owner(client)
    code = f"test-{suffix()}"
    address = {
        "street": "Av. Revolución 1234",
        "neighborhood": "Zona Centro",
        "postal_code": "22000",
        "city": "Tijuana",
        "state": "Baja California",
        "lat": 32.5317,
        "lng": -117.0382,
    }
    body = {
        "code": code,
        "name": "Sucursal Mapa",
        "time_zone": "America/Tijuana",
        "address": address,
        "phone": "+52 (664) 123 4567",
    }
    assert client.post(f"{CASA}/settings/branches", json=body, headers=h).status_code == 201
    public = next(
        b for b in client.get(f"{CASA}/public/profile").json()["branches"] if b["code"] == code
    )
    assert public["address"] == address
    assert public["phone"] == "6641234567"

    branch = next(
        b for b in client.get(f"{CASA}/settings/branches", headers=h).json() if b["code"] == code
    )
    r = client.patch(
        f"{CASA}/settings/branches/{branch['id']}",
        json={"version": branch["version"], "address": {"city": "Rosarito"}, "phone": None},
        headers=h,
    )
    assert r.status_code == 204, r.text
    branch = next(
        b for b in client.get(f"{CASA}/settings/branches", headers=h).json() if b["code"] == code
    )
    assert branch["address"] == {"city": "Rosarito"}
    assert branch["phone"] is None

    for bad in (
        {"address": {"postal_code": "123"}},
        {"address": {"state": "Texas"}},
        {"address": {"lat": 32.5}},
        {"address": {"maps_url": "javascript:alert(1)"}},
        {"phone": "12345"},
    ):
        r = client.patch(
            f"{CASA}/settings/branches/{branch['id']}",
            json={"version": branch["version"], **bad},
            headers=h,
        )
        assert r.status_code == 422, bad
    # Closed again so tests that list the demo branches don't see it.
    r = client.patch(
        f"{CASA}/settings/branches/{branch['id']}",
        json={"version": branch["version"], "is_active": False},
        headers=h,
    )
    assert r.status_code == 204, r.text
