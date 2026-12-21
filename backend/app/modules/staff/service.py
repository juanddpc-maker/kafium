"""Staff accounts. Rules enforced here (not only in the UI):

- Only an owner can create an owner, or change or disable an owner.
- Nobody can disable themselves or change their own role.
- A cafeteria always keeps at least one active owner.
- Disabling, changing the role or resetting the password ends that person's
  sessions (auth_version bump + revoked sessions).
"""

from __future__ import annotations

import re
import uuid
from typing import Any

from sqlalchemy import text
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.core.db import tenant_tx
from app.core.errors import ProblemError
from app.modules.identity.passwords import PasswordPolicyError, check_policy, hash_password
from app.modules.identity.service import AuthenticatedUser, normalize_username, tenant_context
from app.modules.staff.schemas import PasswordIn, RoleOut, StaffIn, StaffList, StaffOut, StaffPatch

_USERNAME = re.compile(r"^[a-z0-9._-]{3,64}$")
OWNER = "owner"


def _problem(status: int, code: str, title: str) -> ProblemError:
    return ProblemError(status, code, title)


def _check_password(password: str) -> None:
    try:
        check_policy(password)
    except PasswordPolicyError as exc:
        raise _problem(422, str(exc.args[0]), "Password does not meet the policy") from exc


def _role_id(s: Session, key: str) -> uuid.UUID:
    rid = s.execute(text("SELECT id FROM kafium.roles WHERE key = :k"), {"k": key}).scalar()
    if rid is None:
        raise _problem(422, "staff.role_invalid", "Unknown role")
    return rid


def _staff_row(s: Session, uid: uuid.UUID) -> Any:
    row = s.execute(
        text(
            "SELECT u.id, u.status, r.key AS role FROM kafium.tenant_users u "
            "LEFT JOIN kafium.tenant_user_roles ur ON ur.tenant_user_id = u.id "
            "LEFT JOIN kafium.roles r ON r.id = ur.role_id "
            "WHERE u.id = :id AND u.kind = 'STAFF' FOR UPDATE OF u"
        ),
        {"id": uid},
    ).first()
    if row is None:
        raise _problem(404, "staff.not_found", "Staff member not found")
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


def _end_sessions(s: Session, uid: uuid.UUID, reason: str) -> None:
    s.execute(
        text("UPDATE kafium.tenant_users SET auth_version = auth_version + 1 WHERE id = :id"),
        {"id": uid},
    )
    s.execute(
        text(
            "UPDATE kafium.user_sessions SET revoked_at = now(), revoke_reason = :r "
            "WHERE tenant_user_id = :id AND revoked_at IS NULL"
        ),
        {"id": uid, "r": reason},
    )


def _is_owner(user: AuthenticatedUser) -> bool:
    return OWNER in user.roles


def list_staff(user: AuthenticatedUser) -> StaffList:
    with tenant_tx(tenant_context(user)) as s:
        rows = s.execute(
            text(
                "SELECT u.id, u.username, u.display_name, u.status, u.last_login_at, "
                "r.key AS role FROM kafium.tenant_users u "
                "LEFT JOIN kafium.tenant_user_roles ur ON ur.tenant_user_id = u.id "
                "LEFT JOIN kafium.roles r ON r.id = ur.role_id "
                "WHERE u.kind = 'STAFF' ORDER BY u.status, u.display_name, u.username"
            )
        ).all()
        roles = s.execute(
            text("SELECT key, name_i18n FROM kafium.roles ORDER BY is_system DESC, key")
        ).all()
    return StaffList(
        staff=[
            StaffOut(
                id=str(r.id),
                username=r.username,
                display_name=r.display_name,
                role=r.role,
                is_active=r.status == "ACTIVE",
                last_login_at=r.last_login_at,
                is_me=r.id == user.id,
            )
            for r in rows
        ],
        roles=[RoleOut(key=r.key, name=r.name_i18n or {}) for r in roles],
    )


def create_staff(user: AuthenticatedUser, body: StaffIn) -> str:
    username = normalize_username(body.username)
    if not _USERNAME.match(username):
        raise _problem(422, "staff.username_invalid", "Invalid username")
    if body.role == OWNER and not _is_owner(user):
        raise _problem(403, "staff.owner_only", "Only an owner can do this")
    _check_password(body.password)
    try:
        with tenant_tx(tenant_context(user)) as s:
            rid = _role_id(s, body.role)
            uid = s.execute(
                text(
                    "INSERT INTO kafium.tenant_users (tenant_id, kind, username, "
                    "username_normalized, password_hash, display_name, status, "
                    "password_changed_at) VALUES (:t, 'STAFF', :u, :u, :h, :d, 'ACTIVE', now()) "
                    "RETURNING id"
                ),
                {
                    "t": user.tenant_id,
                    "u": username,
                    "h": hash_password(body.password),
                    "d": body.display_name,
                },
            ).scalar_one()
            s.execute(
                text(
                    "INSERT INTO kafium.tenant_user_roles (tenant_id, tenant_user_id, role_id) "
                    "VALUES (:t, :u, :r)"
                ),
                {"t": user.tenant_id, "u": uid, "r": rid},
            )
            return str(uid)
    except IntegrityError as exc:
        raise _problem(409, "staff.username_taken", "Username already in use") from exc


def _uid(raw: str) -> uuid.UUID:
    try:
        return uuid.UUID(raw)
    except ValueError as exc:
        raise _problem(404, "staff.not_found", "Staff member not found") from exc


def update_staff(user: AuthenticatedUser, staff_id: str, body: StaffPatch) -> None:
    uid = _uid(staff_id)
    with tenant_tx(tenant_context(user)) as s:
        row = _staff_row(s, uid)
        touches_owner = row.role == OWNER or body.role == OWNER
        changes_access = (body.role is not None and body.role != row.role) or (
            body.is_active is not None and body.is_active != (row.status == "ACTIVE")
        )
        if changes_access and uid == user.id:
            raise _problem(422, "staff.not_yourself", "You can't change your own access")
        if changes_access and touches_owner and not _is_owner(user):
            raise _problem(403, "staff.owner_only", "Only an owner can do this")
        if body.display_name is not None:
            s.execute(
                text("UPDATE kafium.tenant_users SET display_name = :d WHERE id = :id"),
                {"d": body.display_name, "id": uid},
            )
        if body.role is not None and body.role != row.role:
            rid = _role_id(s, body.role)
            s.execute(
                text("DELETE FROM kafium.tenant_user_roles WHERE tenant_user_id = :id"),
                {"id": uid},
            )
            s.execute(
                text(
                    "INSERT INTO kafium.tenant_user_roles (tenant_id, tenant_user_id, role_id) "
                    "VALUES (:t, :u, :r)"
                ),
                {"t": user.tenant_id, "u": uid, "r": rid},
            )
        if body.is_active is not None and body.is_active != (row.status == "ACTIVE"):
            s.execute(
                text("UPDATE kafium.tenant_users SET status = :st WHERE id = :id"),
                {"st": "ACTIVE" if body.is_active else "DISABLED", "id": uid},
            )
        if changes_access:
            if _active_owners(s) == 0:
                raise _problem(422, "staff.last_owner", "Keep at least one active owner")
            _end_sessions(s, uid, "access_changed")


def reset_password(user: AuthenticatedUser, staff_id: str, body: PasswordIn) -> None:
    uid = _uid(staff_id)
    _check_password(body.password)
    with tenant_tx(tenant_context(user)) as s:
        row = _staff_row(s, uid)
        if row.role == OWNER and not _is_owner(user):
            raise _problem(403, "staff.owner_only", "Only an owner can do this")
        s.execute(
            text(
                "UPDATE kafium.tenant_users SET password_hash = :h, password_changed_at = now(), "
                "locked_until = NULL WHERE id = :id"
            ),
            {"h": hash_password(body.password), "id": uid},
        )
        if uid != user.id:
            _end_sessions(s, uid, "password_reset")
