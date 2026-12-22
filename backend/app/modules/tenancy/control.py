"""Kafium Control: create and manage cafeterias (platform users only).

* A cafeteria is never deleted: it is suspended (nobody can enter, data kept) or
  archived (hidden, can be restored). Archiving asks for the slug typed back.
* "New cafeteria" creates the tenant, its settings and branding, the first
  branch, the system roles and the owner account with a temporary password
  that is returned once and never stored in clear.
* Every change writes one append-only row to ``platform_audit_log``.
"""

from __future__ import annotations

import json
import re
import secrets
import uuid
from typing import Any

from sqlalchemy import text
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.core.db import ActorType, DbContext, Scope, tenant_tx
from app.core.errors import ProblemError
from app.modules.identity.passwords import hash_password
from app.modules.identity.service import AuthenticatedUser, normalize_username
from app.modules.tenancy.roles import ensure_system_roles
from app.modules.tenancy.schemas import (
    AuditEntry,
    ControlPersonIn,
    ControlPersonPatch,
    ControlSlugIn,
    ControlTenantDetail,
    ControlTenantIn,
    ControlTenantPatch,
    ControlTenantStatusIn,
    NewTenantResult,
    PasswordResetResult,
    SlugCheck,
    TenantPerson,
)

SLUG = re.compile(r"^[a-z0-9](?:[a-z0-9-]{1,38}[a-z0-9])$")
RESERVED = {
    "control", "api", "app", "www", "admin", "static", "media", "assets", "status", "docs",
    "mail", "kafium",
}  # fmt: skip
# Allowed status moves: suspend/reactivate, archive (from active or suspended), restore.
MOVES = {
    ("ACTIVE", "SUSPENDED"),
    ("SUSPENDED", "ACTIVE"),
    ("PENDING", "ACTIVE"),
    ("ACTIVE", "ARCHIVED"),
    ("SUSPENDED", "ARCHIVED"),
    ("PENDING", "ARCHIVED"),
    ("ARCHIVED", "ACTIVE"),
}


def _problem(status: int, code: str, title: str) -> ProblemError:
    return ProblemError(status, code, title)


def _platform(user: AuthenticatedUser) -> DbContext:
    return DbContext(scope=Scope.PLATFORM, actor_id=user.id, actor_type=ActorType.PLATFORM_USER)


def _system(tenant_id: uuid.UUID, user: AuthenticatedUser) -> DbContext:
    return DbContext(
        scope=Scope.SYSTEM,
        tenant_id=tenant_id,
        actor_id=user.id,
        actor_type=ActorType.PLATFORM_USER,
    )


def _audit(
    s: Session, user: AuthenticatedUser, tenant_id: uuid.UUID | None, action: str, **details: Any
) -> None:
    s.execute(
        text(
            "INSERT INTO kafium.platform_audit_log (actor_platform_id, tenant_id, action, details) "
            "VALUES (:a, :t, :act, CAST(:d AS jsonb))"
        ),
        {"a": user.id, "t": tenant_id, "act": action, "d": json.dumps(details, ensure_ascii=False)},
    )


def temporary_password() -> str:
    """Readable, long enough for the staff policy, never logged."""
    words = secrets.token_urlsafe(12).replace("-", "x").replace("_", "y")
    return f"Kf-{words[:6]}-{words[6:12]}-{words[12:16]}"


def _slug_taken(s: Session, slug: str, owner_id: uuid.UUID | None = None) -> bool:
    """In use by a cafeteria, or kept as another cafeteria's old address."""
    return (
        s.execute(
            text(
                "SELECT 1 FROM kafium.tenants WHERE slug = :s UNION ALL "
                "SELECT 1 FROM kafium.tenant_slug_aliases WHERE slug = :s "
                "AND tenant_id IS DISTINCT FROM :owner"
            ),
            {"s": slug, "owner": owner_id},
        ).first()
        is not None
    )


def check_slug(user: AuthenticatedUser, slug: str) -> SlugCheck:
    slug = slug.strip().lower()
    if not SLUG.match(slug) or slug in RESERVED:
        return SlugCheck(slug=slug, available=False, reason="invalid")
    with tenant_tx(_platform(user)) as s:
        taken = _slug_taken(s, slug)
    return SlugCheck(slug=slug, available=not taken, reason="taken" if taken else None)


def _tenant_row(s: Session, slug: str) -> Any:
    row = s.execute(
        text(
            "SELECT t.id, t.slug, t.legal_name, t.commercial_name, t.status, t.suspended_reason, "
            "t.created_at, st.time_zone, st.currency FROM kafium.tenants t "
            "LEFT JOIN kafium.tenant_settings st ON st.tenant_id = t.id WHERE t.slug = :s"
        ),
        {"s": slug},
    ).one_or_none()
    if row is None:
        raise _problem(404, "control.tenant_not_found", "Cafeteria not found")
    return row


def tenant_detail(user: AuthenticatedUser, slug: str) -> ControlTenantDetail:
    with tenant_tx(_platform(user)) as s:
        t = _tenant_row(s, slug)
        audit = s.execute(
            text(
                "SELECT a.action, a.details, a.at, p.username FROM kafium.platform_audit_log a "
                "LEFT JOIN kafium.platform_users p ON p.id = a.actor_platform_id "
                "WHERE a.tenant_id = :t ORDER BY a.at DESC LIMIT 50"
            ),
            {"t": t.id},
        ).all()
        old_slugs = list(
            s.execute(
                text(
                    "SELECT slug FROM kafium.tenant_slug_aliases WHERE tenant_id = :id "
                    "ORDER BY created_at DESC"
                ),
                {"id": t.id},
            ).scalars()
        )
    with tenant_tx(_system(t.id, user)) as s:
        branches = s.execute(
            text(
                "SELECT code, name, status FROM kafium.branches WHERE archived_at IS NULL "
                "ORDER BY name"
            )
        ).all()
        people = s.execute(
            text(
                "SELECT u.username, u.display_name, u.status, u.last_login_at, r.key AS role "
                "FROM kafium.tenant_users u JOIN kafium.tenant_user_roles ur "
                "ON ur.tenant_user_id = u.id JOIN kafium.roles r ON r.id = ur.role_id "
                "WHERE u.kind = 'STAFF' AND r.key IN ('owner', 'administrator') "
                "ORDER BY r.key DESC, u.username"
            )
        ).all()
        counts = s.execute(
            text(
                "SELECT (SELECT count(*) FROM kafium.tenant_users WHERE kind = 'STAFF') AS staff, "
                "(SELECT count(*) FROM kafium.customers) AS customers, "
                "(SELECT count(*) FROM kafium.orders) AS orders"
            )
        ).one()
    return ControlTenantDetail(
        slug=t.slug,
        old_slugs=old_slugs,
        legal_name=t.legal_name,
        commercial_name=t.commercial_name,
        status=t.status,
        suspended_reason=t.suspended_reason,
        created_at=t.created_at,
        time_zone=t.time_zone,
        currency=t.currency,
        branches=[{"code": b.code, "name": b.name, "status": b.status} for b in branches],
        people=[
            TenantPerson(
                username=p.username,
                display_name=p.display_name,
                role=p.role,
                status=p.status,
                last_login_at=p.last_login_at,
            )
            for p in people
        ],
        staff_count=counts.staff,
        customer_count=counts.customers,
        order_count=counts.orders,
        audit=[
            AuditEntry(action=a.action, details=a.details, at=a.at, by=a.username) for a in audit
        ],
    )


def create_tenant(user: AuthenticatedUser, body: ControlTenantIn) -> NewTenantResult:
    check = check_slug(user, body.slug)
    if not check.available:
        raise _problem(
            409 if check.reason == "taken" else 422,
            "control.slug_taken" if check.reason == "taken" else "control.slug_invalid",
            "That address is taken" if check.reason == "taken" else "Invalid address",
        )
    username = normalize_username(body.owner_username)
    password = temporary_password()
    try:
        with tenant_tx(_platform(user)) as s:
            tenant_id = s.execute(
                text(
                    "INSERT INTO kafium.tenants (slug, legal_name, commercial_name, status, "
                    "created_by) VALUES (:slug, :legal, :name, 'ACTIVE', :by) RETURNING id"
                ),
                {
                    "slug": check.slug,
                    "legal": body.legal_name or body.commercial_name,
                    "name": body.commercial_name,
                    "by": user.id,
                },
            ).scalar_one()
            s.execute(
                text("INSERT INTO kafium.tenant_settings (tenant_id, time_zone) VALUES (:t, :tz)"),
                {"t": tenant_id, "tz": body.time_zone},
            )
            s.execute(
                text(
                    "INSERT INTO kafium.tenant_branding (tenant_id, color_primary, "
                    "color_secondary, color_accent, color_background, tagline) "
                    "VALUES (:t, :p, :s, :a, :b, '{}'::jsonb)"
                ),
                {
                    "t": tenant_id,
                    "p": body.colors.primary,
                    "s": body.colors.secondary,
                    "a": body.colors.accent,
                    "b": body.colors.background,
                },
            )
            _audit(
                s,
                user,
                tenant_id,
                "tenant.created",
                slug=check.slug,
                branch=body.branch_name,
                owner=username,
            )
    except IntegrityError as exc:
        raise _problem(409, "control.slug_taken", "That address is taken") from exc
    with tenant_tx(_system(tenant_id, user)) as s:
        branch_code = body.branch_code or "principal"
        s.execute(
            text(
                "INSERT INTO kafium.branches (tenant_id, code, name, time_zone) "
                "VALUES (:t, :c, :n, :tz)"
            ),
            {"t": tenant_id, "c": branch_code, "n": body.branch_name, "tz": body.time_zone},
        )
        roles = ensure_system_roles(s, tenant_id)
        owner_id = s.execute(
            text(
                "INSERT INTO kafium.tenant_users (tenant_id, kind, username, "
                "username_normalized, password_hash, display_name, status) "
                "VALUES (:t, 'STAFF', :u, :u, :h, :d, 'ACTIVE') RETURNING id"
            ),
            {
                "t": tenant_id,
                "u": username,
                "h": hash_password(password),
                "d": body.owner_display_name,
            },
        ).scalar_one()
        s.execute(
            text(
                "INSERT INTO kafium.tenant_user_roles (tenant_id, tenant_user_id, role_id) "
                "VALUES (:t, :u, :r)"
            ),
            {"t": tenant_id, "u": owner_id, "r": roles["owner"]},
        )
    return NewTenantResult(slug=check.slug, owner_username=username, temporary_password=password)


def update_tenant(
    user: AuthenticatedUser, slug: str, body: ControlTenantPatch
) -> ControlTenantDetail:
    with tenant_tx(_platform(user)) as s:
        t = _tenant_row(s, slug)
        changes = {
            k: v
            for k, v in (("commercial_name", body.commercial_name), ("legal_name", body.legal_name))
            if v is not None
        }
        if changes:
            s.execute(
                text(
                    "UPDATE kafium.tenants SET commercial_name = coalesce(:n, commercial_name), "
                    "legal_name = coalesce(:l, legal_name) WHERE id = :id"
                ),
                {"n": body.commercial_name, "l": body.legal_name, "id": t.id},
            )
            _audit(s, user, t.id, "tenant.updated", **changes)
    return tenant_detail(user, slug)


def change_slug(user: AuthenticatedUser, slug: str, body: ControlSlugIn) -> ControlTenantDetail:
    """New address; the old one is kept as an alias so its links keep working."""
    new = body.new_slug.strip().lower()
    if not SLUG.match(new) or new in RESERVED:
        raise _problem(422, "control.slug_invalid", "That address is not valid")
    try:
        with tenant_tx(_platform(user)) as s:
            t = _tenant_row(s, slug)
            if (body.confirm_slug or "").strip().lower() != t.slug:
                raise _problem(422, "control.confirm_slug", "Type the current address to change it")
            if new == t.slug:
                raise _problem(422, "control.slug_same", "That is already its address")
            if _slug_taken(s, new, t.id):
                raise _problem(409, "control.slug_taken", "That address is taken")
            # Taking back one of its own old addresses: it stops being an alias.
            s.execute(
                text("DELETE FROM kafium.tenant_slug_aliases WHERE slug = :s AND tenant_id = :id"),
                {"s": new, "id": t.id},
            )
            s.execute(
                text("UPDATE kafium.tenants SET slug = :new WHERE id = :id"),
                {"new": new, "id": t.id},
            )
            s.execute(
                text("INSERT INTO kafium.tenant_slug_aliases (slug, tenant_id) VALUES (:s, :id)"),
                {"s": t.slug, "id": t.id},
            )
            _audit(s, user, t.id, "tenant.slug_changed", before=t.slug, after=new)
    except IntegrityError as exc:
        raise _problem(409, "control.slug_taken", "That address is taken") from exc
    return tenant_detail(user, new)


def change_status(
    user: AuthenticatedUser, slug: str, body: ControlTenantStatusIn
) -> ControlTenantDetail:
    with tenant_tx(_platform(user)) as s:
        t = _tenant_row(s, slug)
        if (t.status, body.status) not in MOVES:
            raise _problem(
                409, "control.status_invalid", f"Cannot go from {t.status} to {body.status}"
            )
        if body.status == "ARCHIVED" and (body.confirm_slug or "").strip().lower() != t.slug:
            raise _problem(
                422, "control.confirm_slug", "Type the cafeteria's address to archive it"
            )
        if body.status == "SUSPENDED" and not body.reason:
            raise _problem(422, "control.reason_required", "Say why it is suspended")
        s.execute(
            text("UPDATE kafium.tenants SET status = :st, suspended_reason = :r WHERE id = :id"),
            {
                "st": body.status,
                "r": body.reason if body.status == "SUSPENDED" else None,
                "id": t.id,
            },
        )
        action = {
            "SUSPENDED": "tenant.suspended",
            "ARCHIVED": "tenant.archived",
            "ACTIVE": "tenant.restored" if t.status == "ARCHIVED" else "tenant.reactivated",
        }[body.status]
        _audit(s, user, t.id, action, before=t.status, reason=body.reason)
    return tenant_detail(user, slug)


def reset_owner_password(user: AuthenticatedUser, slug: str, username: str) -> PasswordResetResult:
    """A new temporary password for an owner or administrator; ends their sessions."""
    with tenant_tx(_platform(user)) as s:
        t = _tenant_row(s, slug)
    uname = normalize_username(username)
    password = temporary_password()
    with tenant_tx(_system(t.id, user)) as s:
        target = s.execute(
            text(
                "SELECT u.id FROM kafium.tenant_users u JOIN kafium.tenant_user_roles ur "
                "ON ur.tenant_user_id = u.id JOIN kafium.roles r ON r.id = ur.role_id "
                "WHERE u.username_normalized = :u AND u.kind = 'STAFF' "
                "AND r.key IN ('owner', 'administrator')"
            ),
            {"u": uname},
        ).first()
        if target is None:
            raise _problem(
                404, "control.person_not_found", "No owner or administrator by that name"
            )
        s.execute(
            text(
                "UPDATE kafium.tenant_users SET password_hash = :h, password_changed_at = NULL, "
                "status = 'ACTIVE', locked_until = NULL, auth_version = auth_version + 1 "
                "WHERE id = :id"
            ),
            {"h": hash_password(password), "id": target.id},
        )
    with tenant_tx(_platform(user)) as s:
        _audit(s, user, t.id, "tenant.owner_password_reset", username=uname)
    return PasswordResetResult(username=uname, temporary_password=password)


def _lead(s: Session, uname: str) -> Any:
    """An owner or administrator of the cafeteria in context, or 404."""
    row = s.execute(
        text(
            "SELECT u.id, u.status, u.display_name, r.key AS role, ur.role_id "
            "FROM kafium.tenant_users u JOIN kafium.tenant_user_roles ur "
            "ON ur.tenant_user_id = u.id JOIN kafium.roles r ON r.id = ur.role_id "
            "WHERE u.username_normalized = :u AND u.kind = 'STAFF' "
            "AND r.key IN ('owner', 'administrator') ORDER BY r.key DESC LIMIT 1"
        ),
        {"u": uname},
    ).first()
    if row is None:
        raise _problem(404, "control.person_not_found", "No owner or administrator by that name")
    return row


def _active_owners(s: Session) -> int:
    return s.execute(
        text(
            "SELECT count(DISTINCT u.id) FROM kafium.tenant_users u "
            "JOIN kafium.tenant_user_roles ur ON ur.tenant_user_id = u.id "
            "JOIN kafium.roles r ON r.id = ur.role_id "
            "WHERE r.key = 'owner' AND u.status = 'ACTIVE' AND u.kind = 'STAFF'"
        )
    ).scalar_one()


def _end_sessions(s: Session, uid: uuid.UUID) -> None:
    s.execute(
        text("UPDATE kafium.tenant_users SET auth_version = auth_version + 1 WHERE id = :id"),
        {"id": uid},
    )
    s.execute(
        text(
            "UPDATE kafium.user_sessions SET revoked_at = now(), "
            "revoke_reason = 'access_changed' WHERE tenant_user_id = :id AND revoked_at IS NULL"
        ),
        {"id": uid},
    )


def add_person(user: AuthenticatedUser, slug: str, body: ControlPersonIn) -> PasswordResetResult:
    """A new owner or administrator with a temporary password shown once."""
    with tenant_tx(_platform(user)) as s:
        t = _tenant_row(s, slug)
    uname = normalize_username(body.username)
    password = temporary_password()
    try:
        with tenant_tx(_system(t.id, user)) as s:
            roles = ensure_system_roles(s, t.id)
            uid = s.execute(
                text(
                    "INSERT INTO kafium.tenant_users (tenant_id, kind, username, "
                    "username_normalized, password_hash, display_name, status) "
                    "VALUES (:t, 'STAFF', :u, :u, :h, :d, 'ACTIVE') RETURNING id"
                ),
                {"t": t.id, "u": uname, "h": hash_password(password), "d": body.display_name},
            ).scalar_one()
            s.execute(
                text(
                    "INSERT INTO kafium.tenant_user_roles (tenant_id, tenant_user_id, role_id) "
                    "VALUES (:t, :u, :r)"
                ),
                {"t": t.id, "u": uid, "r": roles[body.role]},
            )
    except IntegrityError as exc:
        raise _problem(409, "control.username_taken", "That username is taken") from exc
    with tenant_tx(_platform(user)) as s:
        _audit(s, user, t.id, "tenant.person_added", username=uname, role=body.role)
    return PasswordResetResult(username=uname, temporary_password=password)


def update_person(
    user: AuthenticatedUser, slug: str, username: str, body: ControlPersonPatch
) -> ControlTenantDetail:
    """Rename, switch owner/administrator, deactivate or reactivate. Never deletes."""
    with tenant_tx(_platform(user)) as s:
        t = _tenant_row(s, slug)
    uname = normalize_username(username)
    changes: dict[str, Any] = {}
    with tenant_tx(_system(t.id, user)) as s:
        p = _lead(s, uname)
        losing_owner = p.role == "owner" and (
            (body.role is not None and body.role != "owner") or body.is_active is False
        )
        if losing_owner and p.status == "ACTIVE" and _active_owners(s) <= 1:
            raise _problem(409, "control.last_owner", "A cafeteria needs at least one active owner")
        if body.display_name is not None and body.display_name != p.display_name:
            s.execute(
                text("UPDATE kafium.tenant_users SET display_name = :d WHERE id = :id"),
                {"d": body.display_name, "id": p.id},
            )
            changes["display_name"] = body.display_name
        if body.role is not None and body.role != p.role:
            roles = ensure_system_roles(s, t.id)
            s.execute(
                text(
                    "DELETE FROM kafium.tenant_user_roles WHERE tenant_user_id = :u "
                    "AND role_id = :r"
                ),
                {"u": p.id, "r": p.role_id},
            )
            s.execute(
                text(
                    "INSERT INTO kafium.tenant_user_roles (tenant_id, tenant_user_id, role_id) "
                    "VALUES (:t, :u, :r) ON CONFLICT DO NOTHING"
                ),
                {"t": t.id, "u": p.id, "r": roles[body.role]},
            )
            _end_sessions(s, p.id)
            changes["role"] = body.role
        if body.is_active is not None and body.is_active != (p.status == "ACTIVE"):
            s.execute(
                text(
                    "UPDATE kafium.tenant_users SET status = :st, locked_until = NULL "
                    "WHERE id = :id"
                ),
                {"st": "ACTIVE" if body.is_active else "DISABLED", "id": p.id},
            )
            if not body.is_active:
                _end_sessions(s, p.id)
            changes["active"] = body.is_active
    if changes:
        with tenant_tx(_platform(user)) as s:
            _audit(s, user, t.id, "tenant.person_updated", username=uname, **changes)
    return tenant_detail(user, slug)
