"""Kafium Control: create and manage cafeterias (never deleted)."""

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
CONTROL = "/api/v1/control"


@pytest.fixture
def client(app_engine: Engine) -> Iterator[TestClient]:
    with TestClient(create_app()) as c:
        yield c


def login(c: TestClient, prefix: str, username: str, password: str) -> dict[str, str]:
    c.cookies.clear()
    r = c.post(
        f"{prefix}/auth/login", json={"username": username, "password": password}, headers=ORIGIN
    )
    assert r.status_code == 200, r.text
    return {**ORIGIN, "X-CSRF-Token": c.cookies.get("kf_csrf", path="/") or ""}


def control(c: TestClient) -> dict[str, str]:
    return login(c, CONTROL, "superadmin", "Control-Demo-2026")


def new_cafe(c: TestClient, h: dict[str, str], **over: object) -> dict:
    slug = f"prueba-{uuid.uuid4().hex[:8]}"
    body = {
        "commercial_name": "Café Prueba",
        "slug": slug,
        "time_zone": "America/Tijuana",
        "branch_name": "Centro",
        "owner_display_name": "Dueña Prueba",
        "owner_username": "duena",
        **over,
    }
    r = c.post(f"{CONTROL}/tenants", json=body, headers=h)
    assert r.status_code == 201, r.text
    return r.json()


def test_superadmin_creates_a_cafeteria_its_owner_can_use(client: TestClient) -> None:
    h = control(client)
    assert (
        client.get(f"{CONTROL}/tenants/slug-check", params={"slug": "casacafe"}, headers=h).json()[
            "available"
        ]
        is False
    )
    reserved = client.get(f"{CONTROL}/tenants/slug-check", params={"slug": "admin"}, headers=h)
    assert reserved.json() == {"slug": "admin", "available": False, "reason": "invalid"}
    # Creating needs CSRF.
    assert client.post(f"{CONTROL}/tenants", json={}, headers=ORIGIN).status_code == 403

    made = new_cafe(client, h)
    slug, password = made["slug"], made["temporary_password"]
    assert made["owner_username"] == "duena" and len(password) >= 12
    again = client.post(
        f"{CONTROL}/tenants",
        json={
            "commercial_name": "Otra",
            "slug": slug,
            "branch_name": "X",
            "owner_display_name": "Y",
            "owner_username": "yyy",
        },
        headers=h,
    )
    assert again.status_code == 409 and again.json()["code"] == "control.slug_taken"

    detail = client.get(f"{CONTROL}/tenants/{slug}", headers=h).json()
    assert detail["status"] == "ACTIVE" and detail["time_zone"] == "America/Tijuana"
    assert detail["branches"] == [{"code": "principal", "name": "Centro", "status": "ACTIVE"}]
    assert [(p["username"], p["role"]) for p in detail["people"]] == [("duena", "owner")]
    assert detail["audit"][0]["action"] == "tenant.created"
    assert detail["audit"][0]["by"] == "superadmin"
    assert password not in str(detail)  # never echoed back

    # The owner enters their own cafeteria and sees only it.
    prefix = f"/api/v1/t/{slug}"
    ho = login(client, prefix, "duena", password)
    me = client.get(f"{prefix}/auth/me", headers=ho).json()
    assert "settings.manage" in me["permissions"] and "cash.correct" in me["permissions"]
    branches = client.get(f"{prefix}/settings/branches", headers=ho).json()
    assert [b["code"] for b in branches] == ["principal"]
    assert client.get("/api/v1/t/casacafe/settings/branches", headers=ho).status_code == 401
    # The same username in another cafeteria is a different account.
    r = client.post(
        "/api/v1/t/casacafe/auth/login",
        json={"username": "duena", "password": password},
        headers=ORIGIN,
    )
    assert r.status_code == 401

    # A cafeteria's owner can't use Kafium Control.
    assert client.get(f"{CONTROL}/tenants/{slug}", headers=ho).status_code == 401


def test_suspend_archive_restore_and_reset_owner_password(client: TestClient) -> None:
    h = control(client)
    made = new_cafe(client, h)
    slug = made["slug"]
    prefix = f"/api/v1/t/{slug}"

    r = client.post(f"{CONTROL}/tenants/{slug}/status", json={"status": "SUSPENDED"}, headers=h)
    assert r.status_code == 422 and r.json()["code"] == "control.reason_required"
    r = client.post(
        f"{CONTROL}/tenants/{slug}/status",
        json={"status": "SUSPENDED", "reason": "Falta de pago"},
        headers=h,
    )
    assert r.status_code == 200 and r.json()["suspended_reason"] == "Falta de pago"
    # Suspended: nobody enters, the menu answers "not available".
    r = client.post(
        f"{prefix}/auth/login",
        json={"username": "duena", "password": made["temporary_password"]},
        headers=ORIGIN,
    )
    assert r.status_code == 403 and r.json()["code"] == "tenant.unavailable"
    assert client.get(f"{prefix}/public/menu").status_code == 403

    h = control(client)
    r = client.post(f"{CONTROL}/tenants/{slug}/status", json={"status": "ACTIVE"}, headers=h)
    assert r.json()["status"] == "ACTIVE"
    login(client, prefix, "duena", made["temporary_password"])

    # Archiving asks for the address typed back; restoring brings it back as it was.
    h = control(client)
    r = client.post(
        f"{CONTROL}/tenants/{slug}/status",
        json={"status": "ARCHIVED", "confirm_slug": "otra"},
        headers=h,
    )
    assert r.status_code == 422 and r.json()["code"] == "control.confirm_slug"
    r = client.post(
        f"{CONTROL}/tenants/{slug}/status",
        json={"status": "ARCHIVED", "confirm_slug": slug.upper()},
        headers=h,
    )
    assert r.status_code == 200 and r.json()["status"] == "ARCHIVED"
    r = client.post(
        f"{CONTROL}/tenants/{slug}/status", json={"status": "SUSPENDED", "reason": "x"}, headers=h
    )
    assert r.status_code == 409
    r = client.post(f"{CONTROL}/tenants/{slug}/status", json={"status": "ACTIVE"}, headers=h)
    assert r.status_code == 200
    assert client.get(f"{CONTROL}/tenants/{slug}", headers=h).json()["branches"]

    # Rename, then reset the owner's password: the old one stops working.
    r = client.patch(f"{CONTROL}/tenants/{slug}", json={"commercial_name": "Café Nuevo"}, headers=h)
    assert r.json()["commercial_name"] == "Café Nuevo"
    reset = client.post(f"{CONTROL}/tenants/{slug}/people/duena/reset-password", headers=h)
    assert reset.status_code == 200, reset.text
    new_password = reset.json()["temporary_password"]
    assert new_password != made["temporary_password"]
    nobody = client.post(f"{CONTROL}/tenants/{slug}/people/nadie/reset-password", headers=h)
    assert nobody.status_code == 404
    actions = [
        a["action"] for a in client.get(f"{CONTROL}/tenants/{slug}", headers=h).json()["audit"]
    ]
    assert actions[:2] == ["tenant.owner_password_reset", "tenant.updated"]
    assert {"tenant.suspended", "tenant.reactivated", "tenant.archived", "tenant.restored"} <= set(
        actions
    )
    old = client.post(
        f"{prefix}/auth/login",
        json={"username": "duena", "password": made["temporary_password"]},
        headers=ORIGIN,
    )
    assert old.status_code == 401
    login(client, prefix, "duena", new_password)


def test_platform_audit_log_is_append_only_and_platform_only(app_engine: Engine) -> None:
    with tenant_tx(DbContext(scope=Scope.PLATFORM), app_engine) as s:
        assert s.execute(text("SELECT count(*) FROM kafium.platform_audit_log")).scalar_one() > 0
        tid = s.execute(text("SELECT id FROM kafium.tenants WHERE slug = 'casacafe'")).scalar_one()
    # A cafeteria's own context sees none of it.
    with tenant_tx(DbContext(scope=Scope.TENANT, tenant_id=tid), app_engine) as s:
        assert s.execute(text("SELECT count(*) FROM kafium.platform_audit_log")).scalar_one() == 0
    for stmt in (
        "UPDATE kafium.platform_audit_log SET action = 'tenant.x'",
        "DELETE FROM kafium.platform_audit_log",
    ):
        with pytest.raises(sqlalchemy.exc.DBAPIError):
            with tenant_tx(DbContext(scope=Scope.PLATFORM), app_engine) as s:
                s.execute(text(stmt))


def test_changing_the_address_keeps_the_old_one_leading_to_the_new(client: TestClient) -> None:
    h = control(client)
    old = new_cafe(client, h)["slug"]
    new = f"nueva-{uuid.uuid4().hex[:8]}"
    path = f"{CONTROL}/tenants/{old}/slug"

    # The current address must be typed back, and the new one must be free and valid.
    r = client.post(path, json={"new_slug": new, "confirm_slug": "otra"}, headers=h)
    assert r.json()["code"] == "control.confirm_slug"
    for bad, code in (("casacafe", "control.slug_taken"), ("Con Espacios", "control.slug_invalid")):
        r = client.post(path, json={"new_slug": bad, "confirm_slug": old}, headers=h)
        assert r.json()["code"] == code, r.text

    r = client.post(path, json={"new_slug": new, "confirm_slug": old}, headers=h)
    assert r.status_code == 200, r.text
    assert r.json()["slug"] == new
    assert r.json()["old_slugs"] == [old]
    assert r.json()["audit"][0]["action"] == "tenant.slug_changed"

    # Public API: the new address works; the old one names the new one.
    assert client.get(f"/api/v1/t/{new}/public/profile").status_code == 200
    moved = client.get(f"/api/v1/t/{old}/public/profile")
    assert moved.status_code == 404
    assert moved.json()["code"] == "tenant.moved"
    assert moved.headers["X-Kafium-Tenant-Slug"] == new

    # Nobody else can take the old address; the cafeteria itself can take it back.
    assert not client.get(f"{CONTROL}/tenants/slug-check", params={"slug": old}, headers=h).json()[
        "available"
    ]
    back = client.post(
        f"{CONTROL}/tenants/{new}/slug", json={"new_slug": old, "confirm_slug": new}, headers=h
    )
    assert back.status_code == 200, back.text
    assert back.json()["slug"] == old
    assert back.json()["old_slugs"] == [new]


def test_slug_aliases_are_platform_only(app_engine: Engine) -> None:
    with tenant_tx(DbContext(scope=Scope.PLATFORM), app_engine) as s:
        assert s.execute(text("SELECT count(*) FROM kafium.tenant_slug_aliases")).scalar_one() > 0
    some_tenant = uuid.uuid4()
    with tenant_tx(DbContext(scope=Scope.TENANT, tenant_id=some_tenant), app_engine) as s:
        assert s.execute(text("SELECT count(*) FROM kafium.tenant_slug_aliases")).scalar_one() == 0


def test_control_adds_and_manages_owners_and_administrators(client: TestClient) -> None:
    h = control(client)
    slug = new_cafe(client, h)["slug"]
    people = f"{CONTROL}/tenants/{slug}/people"

    r = client.post(
        people,
        json={"display_name": "Ana Admin", "username": "ana", "role": "administrator"},
        headers=h,
    )
    assert r.status_code == 201, r.text
    password = r.json()["temporary_password"]
    taken = client.post(
        people, json={"display_name": "Otra", "username": "ANA", "role": "owner"}, headers=h
    )
    assert taken.json()["code"] == "control.username_taken"

    # The only owner can't be demoted or switched off.
    for body in ({"role": "administrator"}, {"is_active": False}):
        r = client.patch(f"{people}/duena", json=body, headers=h)
        assert r.json()["code"] == "control.last_owner", r.text

    # Ana becomes owner; then the first owner can step down to administrator.
    r = client.patch(f"{people}/ana", json={"role": "owner", "display_name": "Ana R."}, headers=h)
    assert r.status_code == 200, r.text
    ana = next(p for p in r.json()["people"] if p["username"] == "ana")
    assert (ana["role"], ana["display_name"]) == ("owner", "Ana R.")
    r = client.patch(f"{people}/duena", json={"role": "administrator"}, headers=h)
    assert r.status_code == 200, r.text

    # Ana signs in; once switched off she can't.
    tenant = f"/api/v1/t/{slug}"
    login(client, tenant, "ana", password)
    h = control(client)
    r = client.patch(f"{people}/duena", json={"is_active": False}, headers=h)
    assert r.status_code == 200
    duena = next(p for p in r.json()["people"] if p["username"] == "duena")
    assert duena["status"] == "DISABLED"
    actions = [a["action"] for a in r.json()["audit"]]
    assert "tenant.person_added" in actions and "tenant.person_updated" in actions
    assert client.patch(f"{people}/nadie", json={"is_active": True}, headers=h).status_code == 404
