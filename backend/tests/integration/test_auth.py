"""Kafium Identity end to end through the API (brief §38.2, AUTHENTICATION.md).

Uses the demo accounts from the seeder plus throwaway accounts created here.
"""

from __future__ import annotations

import logging
import uuid
from collections.abc import Iterator

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import Engine, text

from app.core.db import DbContext, Scope, tenant_tx
from app.main import create_app
from app.modules.identity.passwords import hash_password

ORIGIN = {"Origin": "http://localhost:3000"}
CASA = "/api/v1/t/casacafe"
ORIGEN = "/api/v1/t/cafeorigen"
CONTROL = "/api/v1/control"


@pytest.fixture
def client(app_engine: Engine) -> Iterator[TestClient]:
    # A fresh client (and cookie jar) per test.
    with TestClient(create_app()) as c:
        yield c


def login(c: TestClient, prefix: str, username: str, password: str, **kw):
    headers = kw.pop("headers", ORIGIN)
    return c.post(
        f"{prefix}/auth/login", json={"username": username, "password": password}, headers=headers
    )


def csrf(c: TestClient) -> dict[str, str]:
    return {**ORIGIN, "X-CSRF-Token": c.cookies.get("kf_csrf", path="/") or ""}


def cookie(c: TestClient, name: str, path: str) -> str:
    value = c.cookies.get(name, path=path)
    assert value, f"cookie {name} at {path} missing"
    return value


def _tenant_id(engine: Engine, slug: str) -> uuid.UUID:
    with tenant_tx(DbContext(scope=Scope.PLATFORM), engine) as s:
        return s.execute(
            text("SELECT id FROM kafium.tenants WHERE slug = :s"), {"s": slug}
        ).scalar_one()


def make_staff(engine: Engine, slug: str, password: str, role: str | None = "owner") -> str:
    """Create a throwaway staff account and return its username."""
    username = f"t{uuid.uuid4().hex[:10]}"
    tid = _tenant_id(engine, slug)
    with tenant_tx(DbContext(scope=Scope.SYSTEM, tenant_id=tid), engine) as s:
        uid = s.execute(
            text(
                "INSERT INTO kafium.tenant_users (tenant_id, kind, username, "
                "username_normalized, password_hash) VALUES (:t, 'STAFF', :u, :u, :h) "
                "RETURNING id"
            ),
            {"t": tid, "u": username, "h": hash_password(password)},
        ).scalar_one()
        if role:
            s.execute(
                text(
                    "INSERT INTO kafium.tenant_user_roles (tenant_id, tenant_user_id, role_id) "
                    "SELECT :t, :uid, id FROM kafium.roles WHERE key = :r"
                ),
                {"t": tid, "uid": uid, "r": role},
            )
    return username


# ------------------------------------------------------------------ login


def test_admin_logs_into_own_cafeteria(client: TestClient) -> None:
    r = login(client, CASA, "admin", "CasaCafe-Demo-2026")
    assert r.status_code == 200, r.text
    body = r.json()
    assert body["user"]["username"] == "admin"
    assert body["roles"] == ["owner"]
    assert "admin.dashboard.read" in body["permissions"]
    assert "password" not in r.text.lower()
    me = client.get(f"{CASA}/auth/me")
    assert me.status_code == 200
    assert me.json()["user"]["display_name"] == "Admin Casa Café"


def test_same_username_is_a_different_account_per_cafeteria(client: TestClient) -> None:
    # Casa Café's admin password does not open Café Origen's admin, and vice versa.
    assert login(client, ORIGEN, "admin", "CasaCafe-Demo-2026").status_code == 401
    assert login(client, CASA, "admin", "CafeOrigen-Demo-2026").status_code == 401
    casa = login(client, CASA, "admin", "CasaCafe-Demo-2026").json()
    origen = login(client, ORIGEN, "admin", "CafeOrigen-Demo-2026").json()
    assert casa["user"]["id"] != origen["user"]["id"]


def test_casa_cafe_token_is_rejected_by_cafe_origen(client: TestClient) -> None:
    assert login(client, CASA, "admin", "CasaCafe-Demo-2026").status_code == 200
    token = cookie(client, "kf_at", CASA)
    # The browser would never send it there (path-scoped); a crafted request still fails.
    with TestClient(create_app()) as other:
        r = other.get(f"{ORIGEN}/auth/me", headers={"Cookie": f"kf_at={token}"})
        assert r.status_code == 401
        assert r.json()["code"] == "auth.unauthenticated"
        r = other.get(f"{ORIGEN}/admin/overview", headers={"Cookie": f"kf_at={token}"})
        assert r.status_code == 401


def test_bad_credentials_get_one_generic_answer(client: TestClient) -> None:
    wrong = login(client, CASA, "admin", "not-the-password")
    unknown = login(client, CASA, "nobody-here", "not-the-password")
    invalid_name = login(client, CASA, "<script>", "x")
    for r in (wrong, unknown, invalid_name):
        assert r.status_code == 401
        assert r.json()["code"] == "auth.invalid_credentials"
    assert "kf_at" not in client.cookies


def test_login_requires_a_trusted_origin(client: TestClient) -> None:
    r = login(client, CASA, "admin", "CasaCafe-Demo-2026", headers={})
    assert r.status_code == 403 and r.json()["code"] == "auth.origin_rejected"
    r = login(
        client, CASA, "admin", "CasaCafe-Demo-2026", headers={"Origin": "https://evil.example"}
    )
    assert r.status_code == 403


def test_login_rejects_form_posts(client: TestClient) -> None:
    r = client.post(
        f"{CASA}/auth/login", data={"username": "admin", "password": "x"}, headers=ORIGIN
    )
    assert r.status_code == 422


def test_cookies_are_httponly_and_path_scoped(client: TestClient) -> None:
    r = login(client, CASA, "admin", "CasaCafe-Demo-2026")
    set_cookies = r.headers.get_list("set-cookie")
    at = next(c for c in set_cookies if c.startswith("kf_at="))
    rt = next(c for c in set_cookies if c.startswith("kf_rt="))
    cs = next(c for c in set_cookies if c.startswith("kf_csrf="))
    assert "HttpOnly" in at and "Path=/api/v1/t/casacafe" in at and "SameSite=lax" in at
    assert "HttpOnly" in rt and "Path=/api/v1/t/casacafe/auth/refresh" in rt
    assert "SameSite=strict" in rt
    assert "HttpOnly" not in cs and "Path=/" in cs
    assert "Domain=" not in at + rt + cs
    assert r.headers["cache-control"] == "no-store"


def test_password_never_reaches_the_logs(
    client: TestClient, caplog: pytest.LogCaptureFixture
) -> None:
    caplog.set_level(logging.DEBUG)
    login(client, CASA, "admin", "Secret-Value-For-Log-Test")
    login(client, CASA, "admin", "CasaCafe-Demo-2026")
    assert "Secret-Value-For-Log-Test" not in caplog.text
    assert "CasaCafe-Demo-2026" not in caplog.text


# ---------------------------------------------------- refresh and logout


def test_refresh_rotates_and_reuse_revokes_the_session(client: TestClient) -> None:
    assert login(client, CASA, "admin", "CasaCafe-Demo-2026").status_code == 200
    first_rt = cookie(client, "kf_rt", f"{CASA}/auth/refresh")
    r = client.post(f"{CASA}/auth/refresh", headers=csrf(client))
    assert r.status_code == 200, r.text
    second_rt = cookie(client, "kf_rt", f"{CASA}/auth/refresh")
    assert second_rt != first_rt
    assert client.get(f"{CASA}/auth/me").status_code == 200

    # Someone replays the old refresh token: the whole session dies.
    client.cookies.set("kf_rt", first_rt, path=f"{CASA}/auth/refresh")
    assert client.post(f"{CASA}/auth/refresh", headers=csrf(client)).status_code == 401
    assert client.get(f"{CASA}/auth/me").status_code == 401
    client.cookies.set("kf_rt", second_rt, path=f"{CASA}/auth/refresh")
    assert client.post(f"{CASA}/auth/refresh", headers=csrf(client)).status_code == 401


def test_refresh_needs_csrf(client: TestClient) -> None:
    login(client, CASA, "admin", "CasaCafe-Demo-2026")
    r = client.post(f"{CASA}/auth/refresh", headers=ORIGIN)
    assert r.status_code == 403 and r.json()["code"] == "auth.csrf_failed"


def test_refresh_token_of_one_cafeteria_fails_on_another(client: TestClient) -> None:
    login(client, CASA, "admin", "CasaCafe-Demo-2026")
    rt = cookie(client, "kf_rt", f"{CASA}/auth/refresh")
    client.cookies.set("kf_rt", rt, path=f"{ORIGEN}/auth/refresh")
    assert client.post(f"{ORIGEN}/auth/refresh", headers=csrf(client)).status_code == 401


def test_logout_needs_csrf_and_ends_the_session(client: TestClient) -> None:
    login(client, CASA, "admin", "CasaCafe-Demo-2026")
    token = cookie(client, "kf_at", CASA)
    assert client.post(f"{CASA}/auth/logout", headers=ORIGIN).status_code == 403
    assert client.post(f"{CASA}/auth/logout", headers=csrf(client)).status_code == 204
    assert client.get(f"{CASA}/auth/me").status_code == 401
    # The old access token is dead too, even before it expires.
    with TestClient(create_app()) as other:
        assert other.get(f"{CASA}/auth/me", headers={"Cookie": f"kf_at={token}"}).status_code == 401


# ------------------------------------------------------- authorization


def test_cashier_cannot_open_the_admin_panel(client: TestClient) -> None:
    r = login(client, CASA, "cajero", "Cajero-Demo-2026")
    assert r.status_code == 200
    assert r.json()["permissions"] == [
        "cash.manage",
        "catalog.read",
        "customers.read",
        "customers.write",
        "pos.access",
    ]
    r = client.get(f"{CASA}/admin/overview")
    assert r.status_code == 403 and r.json()["code"] == "auth.forbidden"


def test_admin_overview_shows_only_own_cafeteria(client: TestClient) -> None:
    login(client, ORIGEN, "admin", "CafeOrigen-Demo-2026")
    body = client.get(f"{ORIGEN}/admin/overview").json()
    assert body["commercial_name"] == "Café Origen"
    assert [b["code"] for b in body["branches"]] == ["principal"]


def test_disabled_user_is_cut_off_on_the_next_request(
    client: TestClient, app_engine: Engine
) -> None:
    username = make_staff(app_engine, "casacafe", "Temporary-Pass-42")
    assert login(client, CASA, username, "Temporary-Pass-42").status_code == 200
    assert client.get(f"{CASA}/auth/me").status_code == 200
    tid = _tenant_id(app_engine, "casacafe")
    with tenant_tx(DbContext(scope=Scope.SYSTEM, tenant_id=tid), app_engine) as s:
        s.execute(
            text("UPDATE kafium.tenant_users SET status = 'DISABLED' WHERE username = :u"),
            {"u": username},
        )
    assert client.get(f"{CASA}/auth/me").status_code == 401
    assert login(client, CASA, username, "Temporary-Pass-42").status_code == 401


def test_repeated_failures_lock_the_account(client: TestClient, app_engine: Engine) -> None:
    username = make_staff(app_engine, "casacafe", "Lockout-Pass-42")
    for _ in range(5):
        assert login(client, CASA, username, "wrong-password").status_code == 401
    # Correct password, same generic answer while locked.
    r = login(client, CASA, username, "Lockout-Pass-42")
    assert r.status_code == 401 and r.json()["code"] == "auth.invalid_credentials"
    # Same username at the other cafeteria is unaffected (and simply doesn't exist).
    assert login(client, ORIGEN, "admin", "CafeOrigen-Demo-2026").status_code == 200


def test_login_attempts_store_no_usernames(app_engine: Engine, client: TestClient) -> None:
    login(client, CASA, "admin", "wrong-for-attempts-test")
    tid = _tenant_id(app_engine, "casacafe")
    with tenant_tx(DbContext(scope=Scope.AUTH, tenant_id=tid), app_engine) as s:
        cols = s.execute(
            text(
                "SELECT column_name FROM information_schema.columns "
                "WHERE table_schema = 'kafium' AND table_name = 'login_attempts'"
            )
        ).scalars()
        assert "username" not in set(cols)


# ------------------------------------------------------- Kafium Control


def test_control_login_and_tenant_list(client: TestClient) -> None:
    r = login(client, CONTROL, "superadmin", "Control-Demo-2026")
    assert r.status_code == 200, r.text
    assert r.json()["roles"] == ["SUPER_ADMIN"]
    tenants = client.get(f"{CONTROL}/tenants")
    assert tenants.status_code == 200
    assert {t["slug"] for t in tenants.json()} >= {"casacafe", "cafeorigen"}
    assert client.post(f"{CONTROL}/auth/refresh", headers=csrf(client)).status_code == 200
    assert client.post(f"{CONTROL}/auth/logout", headers=csrf(client)).status_code == 204
    assert client.get(f"{CONTROL}/tenants").status_code == 401


def test_tenant_and_control_tokens_do_not_cross(client: TestClient) -> None:
    login(client, CASA, "admin", "CasaCafe-Demo-2026")
    tenant_token = cookie(client, "kf_at", CASA)
    login(client, CONTROL, "superadmin", "Control-Demo-2026")
    control_token = cookie(client, "kf_at", CONTROL)
    with TestClient(create_app()) as other:
        r = other.get(f"{CONTROL}/tenants", headers={"Cookie": f"kf_at={tenant_token}"})
        assert r.status_code == 401
        r = other.get(f"{CASA}/admin/overview", headers={"Cookie": f"kf_at={control_token}"})
        assert r.status_code == 401


def test_tenant_admin_cannot_use_control_login(client: TestClient) -> None:
    assert login(client, CONTROL, "admin", "CasaCafe-Demo-2026").status_code == 401


def test_endpoints_without_session_are_401(client: TestClient) -> None:
    for path in (f"{CASA}/auth/me", f"{CASA}/admin/overview", f"{CONTROL}/tenants"):
        r = client.get(path)
        assert r.status_code == 401, path
