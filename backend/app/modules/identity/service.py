"""Login, refresh, logout and request authentication for both scopes.

Tenant flows run in ``auth`` scope with the resolved tenant; Kafium Control
flows run in ``auth`` scope with no tenant. Authenticated requests then run in
``tenant`` / ``platform`` scope. Every check re-reads the session and the user
from the database, so a revoked session or a disabled user stops working on the
next request (docs/AUTHENTICATION.md §5.2).
"""

from __future__ import annotations

import re
import unicodedata
import uuid
from dataclasses import dataclass, field
from datetime import UTC, datetime, timedelta

from sqlalchemy import text
from sqlalchemy.orm import Session

from app.core.config import get_settings
from app.core.db import ActorType, DbContext, Scope, tenant_tx
from app.core.errors import ProblemError
from app.modules.identity import passwords, tokens

USERNAME_RE = re.compile(r"^[a-z0-9._-]{3,64}$")
LOCKOUT_FAILURES = 5
LOCKOUT_WINDOW = timedelta(minutes=15)


@dataclass(frozen=True, slots=True)
class AuthenticatedUser:
    id: uuid.UUID
    session_id: uuid.UUID
    tenant_id: uuid.UUID | None
    kind: str  # STAFF | CUSTOMER | PLATFORM
    username: str
    display_name: str | None
    roles: tuple[str, ...]
    permissions: frozenset[str] = field(default_factory=frozenset)

    def has(self, permission: str) -> bool:
        return permission in self.permissions


@dataclass(frozen=True, slots=True)
class IssuedSession:
    user: AuthenticatedUser
    access_token: str
    access_max_age: int
    refresh_token: str
    refresh_max_age: int


def invalid_credentials() -> ProblemError:
    # Same answer for unknown user, wrong password, disabled or locked account.
    return ProblemError(401, "auth.invalid_credentials", "Invalid username or password")


def unauthenticated() -> ProblemError:
    return ProblemError(401, "auth.unauthenticated", "Authentication required")


def normalize_username(username: str) -> str:
    return unicodedata.normalize("NFKC", username).strip().lower()


def _now() -> datetime:
    return datetime.now(UTC)


# --------------------------------------------------------------------- shared


def _recent_failures(s: Session, tenant_id: uuid.UUID | None, ident: bytes) -> int:
    """Failures since the last success, within the lockout window."""
    return s.execute(
        text(
            "SELECT count(*) FROM kafium.login_attempts a "
            "WHERE a.tenant_id IS NOT DISTINCT FROM :tid AND a.identifier_hash = :ident "
            "  AND NOT a.success AND a.attempted_at > :since "
            "  AND a.attempted_at > COALESCE((SELECT max(b.attempted_at) "
            "      FROM kafium.login_attempts b "
            "      WHERE b.tenant_id IS NOT DISTINCT FROM :tid "
            "        AND b.identifier_hash = :ident AND b.success), '-infinity')"
        ),
        {"tid": tenant_id, "ident": ident, "since": _now() - LOCKOUT_WINDOW},
    ).scalar_one()


def _record_attempt(
    s: Session, scope: str, tenant_id: uuid.UUID | None, ident: bytes, ip: str | None, ok: bool
) -> None:
    s.execute(
        text(
            "INSERT INTO kafium.login_attempts (scope, tenant_id, identifier_hash, ip, success) "
            "VALUES (:scope, :tid, :ident, CAST(:ip AS inet), :ok)"
        ),
        {"scope": scope, "tid": tenant_id, "ident": ident, "ip": ip, "ok": ok},
    )


def _new_refresh_token(
    s: Session, session_id: uuid.UUID, tenant_id: uuid.UUID | None, expires_at: datetime
) -> tuple[uuid.UUID, str]:
    raw = tokens.new_opaque_token()
    token_id = s.execute(
        text(
            "INSERT INTO kafium.refresh_tokens (session_id, tenant_id, token_hash, expires_at) "
            "VALUES (:sid, :tid, :hash, :exp) RETURNING id"
        ),
        {"sid": session_id, "tid": tenant_id, "hash": tokens.hash_token(raw), "exp": expires_at},
    ).scalar_one()
    return token_id, raw


def _lifetimes(platform: bool) -> tuple[timedelta, timedelta]:
    st = get_settings()
    if platform:
        return (
            timedelta(minutes=st.platform_session_idle_minutes),
            timedelta(minutes=st.platform_session_max_minutes),
        )
    return (
        timedelta(minutes=st.staff_session_idle_minutes),
        timedelta(minutes=st.staff_session_max_minutes),
    )


def _clip_ua(user_agent: str | None) -> str | None:
    return user_agent[:400] if user_agent else None


# --------------------------------------------------------------------- tenant


def _tenant_permissions(s: Session, user_id: uuid.UUID) -> tuple[tuple[str, ...], frozenset[str]]:
    rows = s.execute(
        text(
            "SELECT r.key, rp.permission_code FROM kafium.tenant_user_roles ur "
            "JOIN kafium.roles r ON r.tenant_id = ur.tenant_id AND r.id = ur.role_id "
            "LEFT JOIN kafium.role_permissions rp "
            "  ON rp.tenant_id = r.tenant_id AND rp.role_id = r.id "
            "WHERE ur.tenant_user_id = :uid"
        ),
        {"uid": user_id},
    ).all()
    roles = tuple(sorted({r.key for r in rows}))
    perms = frozenset(r.permission_code for r in rows if r.permission_code)
    return roles, perms


def login_tenant_staff(
    tenant_id: uuid.UUID,
    username: str,
    password: str,
    *,
    ip: str | None,
    user_agent: str | None,
) -> IssuedSession:
    uname = normalize_username(username)
    ident = tokens.identifier_hash("TENANT", str(tenant_id), uname)
    ctx = DbContext(scope=Scope.AUTH, tenant_id=tenant_id, actor_type=ActorType.ANON)
    idle, absolute = _lifetimes(platform=False)
    issued: IssuedSession | None = None

    with tenant_tx(ctx) as s:
        row = None
        if USERNAME_RE.match(uname):
            row = s.execute(
                text(
                    "SELECT id, username, display_name, password_hash, status, locked_until, "
                    "       auth_version "
                    "FROM kafium.tenant_users "
                    "WHERE username_normalized = :u AND kind = 'STAFF'"
                ),
                {"u": uname},
            ).one_or_none()
        locked = _recent_failures(s, tenant_id, ident) >= LOCKOUT_FAILURES
        password_ok = passwords.verify_password(row.password_hash if row else None, password)
        now = _now()
        usable = (
            row is not None
            and password_ok
            and not locked
            and row.status == "ACTIVE"
            and (row.locked_until is None or row.locked_until <= now)
        )
        _record_attempt(s, "TENANT", tenant_id, ident, ip, usable)
        if usable:
            assert row is not None
            if passwords.needs_rehash(row.password_hash):
                s.execute(
                    text("UPDATE kafium.tenant_users SET password_hash = :h WHERE id = :id"),
                    {"h": passwords.hash_password(password), "id": row.id},
                )
            s.execute(
                text("UPDATE kafium.tenant_users SET last_login_at = now() WHERE id = :id"),
                {"id": row.id},
            )
            expires_at = now + absolute
            session_id = s.execute(
                text(
                    "INSERT INTO kafium.user_sessions (scope, tenant_id, tenant_user_id, ip, "
                    "  user_agent, idle_expires_at, expires_at) "
                    "VALUES ('TENANT', :tid, :uid, CAST(:ip AS inet), :ua, :idle, :exp) "
                    "RETURNING id"
                ),
                {
                    "tid": tenant_id,
                    "uid": row.id,
                    "ip": ip,
                    "ua": _clip_ua(user_agent),
                    "idle": min(now + idle, expires_at),
                    "exp": expires_at,
                },
            ).scalar_one()
            _, refresh_raw = _new_refresh_token(s, session_id, tenant_id, expires_at)

    # The transaction is committed here, failed attempts included.
    if row is None or not usable:
        raise invalid_credentials()

    with tenant_tx(
        DbContext(
            scope=Scope.TENANT,
            tenant_id=tenant_id,
            actor_id=row.id,
            actor_type=ActorType.TENANT_USER,
        )
    ) as s:
        roles, perms = _tenant_permissions(s, row.id)

    access, access_age = tokens.issue_access_token(
        audience=tokens.AUD_TENANT,
        user_id=row.id,
        session_id=session_id,
        tenant_id=tenant_id,
        kind="STAFF",
        auth_version=row.auth_version,
    )
    issued = IssuedSession(
        user=AuthenticatedUser(
            id=row.id,
            session_id=session_id,
            tenant_id=tenant_id,
            kind="STAFF",
            username=row.username,
            display_name=row.display_name,
            roles=roles,
            permissions=perms,
        ),
        access_token=access,
        access_max_age=access_age,
        refresh_token=refresh_raw,
        refresh_max_age=int(absolute.total_seconds()),
    )
    return issued


def authenticate_tenant(tenant_id: uuid.UUID, access_token: str | None) -> AuthenticatedUser:
    if not access_token:
        raise unauthenticated()
    claims = tokens.decode_access_token(access_token, audience=tokens.AUD_TENANT)
    if claims is None or claims.tenant_id != tenant_id or claims.kind != "STAFF":
        raise unauthenticated()
    ctx = DbContext(
        scope=Scope.TENANT,
        tenant_id=tenant_id,
        actor_id=claims.user_id,
        actor_type=ActorType.TENANT_USER,
    )
    with tenant_tx(ctx) as s:
        row = s.execute(
            text(
                "SELECT u.id, u.username, u.display_name, u.kind, u.status, u.auth_version, "
                "       ss.revoked_at, ss.expires_at, ss.idle_expires_at "
                "FROM kafium.user_sessions ss "
                "JOIN kafium.tenant_users u "
                "  ON u.tenant_id = ss.tenant_id AND u.id = ss.tenant_user_id "
                "WHERE ss.id = :sid AND ss.tenant_user_id = :uid"
            ),
            {"sid": claims.session_id, "uid": claims.user_id},
        ).one_or_none()
        now = _now()
        if (
            row is None
            or row.revoked_at is not None
            or row.expires_at <= now
            or row.idle_expires_at <= now
            or row.status != "ACTIVE"
            or row.auth_version != claims.auth_version
        ):
            raise unauthenticated()
        roles, perms = _tenant_permissions(s, row.id)
    return AuthenticatedUser(
        id=row.id,
        session_id=claims.session_id,
        tenant_id=tenant_id,
        kind=row.kind,
        username=row.username,
        display_name=row.display_name,
        roles=roles,
        permissions=perms,
    )


# ------------------------------------------------------------------- platform


def _platform_permissions(s: Session, role: str) -> frozenset[str]:
    return frozenset(
        s.execute(
            text("SELECT permission_code FROM kafium.platform_role_permissions WHERE role = :r"),
            {"r": role},
        ).scalars()
    )


def login_platform(
    username: str, password: str, *, ip: str | None, user_agent: str | None
) -> IssuedSession:
    uname = normalize_username(username)
    ident = tokens.identifier_hash("PLATFORM", uname)
    ctx = DbContext(scope=Scope.AUTH, actor_type=ActorType.ANON)
    idle, absolute = _lifetimes(platform=True)

    with tenant_tx(ctx) as s:
        row = None
        if USERNAME_RE.match(uname):
            row = s.execute(
                text(
                    "SELECT id, username, display_name, password_hash, status, locked_until, "
                    "       auth_version, role "
                    "FROM kafium.platform_users WHERE username_normalized = :u"
                ),
                {"u": uname},
            ).one_or_none()
        locked = _recent_failures(s, None, ident) >= LOCKOUT_FAILURES
        password_ok = passwords.verify_password(row.password_hash if row else None, password)
        now = _now()
        usable = (
            row is not None
            and password_ok
            and not locked
            and row.status == "ACTIVE"
            and (row.locked_until is None or row.locked_until <= now)
        )
        _record_attempt(s, "PLATFORM", None, ident, ip, usable)
        if usable:
            assert row is not None
            if passwords.needs_rehash(row.password_hash):
                s.execute(
                    text("UPDATE kafium.platform_users SET password_hash = :h WHERE id = :id"),
                    {"h": passwords.hash_password(password), "id": row.id},
                )
            s.execute(
                text("UPDATE kafium.platform_users SET last_login_at = now() WHERE id = :id"),
                {"id": row.id},
            )
            expires_at = now + absolute
            session_id = s.execute(
                text(
                    "INSERT INTO kafium.user_sessions (scope, platform_user_id, ip, user_agent, "
                    "  idle_expires_at, expires_at) "
                    "VALUES ('PLATFORM', :uid, CAST(:ip AS inet), :ua, :idle, :exp) RETURNING id"
                ),
                {
                    "uid": row.id,
                    "ip": ip,
                    "ua": _clip_ua(user_agent),
                    "idle": min(now + idle, expires_at),
                    "exp": expires_at,
                },
            ).scalar_one()
            _, refresh_raw = _new_refresh_token(s, session_id, None, expires_at)
            perms = _platform_permissions(s, row.role)

    if row is None or not usable:
        raise invalid_credentials()

    access, access_age = tokens.issue_access_token(
        audience=tokens.AUD_PLATFORM,
        user_id=row.id,
        session_id=session_id,
        tenant_id=None,
        kind="PLATFORM",
        auth_version=row.auth_version,
    )
    return IssuedSession(
        user=AuthenticatedUser(
            id=row.id,
            session_id=session_id,
            tenant_id=None,
            kind="PLATFORM",
            username=row.username,
            display_name=row.display_name,
            roles=(row.role,),
            permissions=perms,
        ),
        access_token=access,
        access_max_age=access_age,
        refresh_token=refresh_raw,
        refresh_max_age=int(absolute.total_seconds()),
    )


def authenticate_platform(access_token: str | None) -> AuthenticatedUser:
    if not access_token:
        raise unauthenticated()
    claims = tokens.decode_access_token(access_token, audience=tokens.AUD_PLATFORM)
    if claims is None or claims.tenant_id is not None or claims.kind != "PLATFORM":
        raise unauthenticated()
    ctx = DbContext(
        scope=Scope.PLATFORM, actor_id=claims.user_id, actor_type=ActorType.PLATFORM_USER
    )
    with tenant_tx(ctx) as s:
        row = s.execute(
            text(
                "SELECT u.id, u.username, u.display_name, u.role, u.status, u.auth_version, "
                "       ss.revoked_at, ss.expires_at, ss.idle_expires_at "
                "FROM kafium.user_sessions ss "
                "JOIN kafium.platform_users u ON u.id = ss.platform_user_id "
                "WHERE ss.id = :sid AND ss.platform_user_id = :uid"
            ),
            {"sid": claims.session_id, "uid": claims.user_id},
        ).one_or_none()
        now = _now()
        if (
            row is None
            or row.revoked_at is not None
            or row.expires_at <= now
            or row.idle_expires_at <= now
            or row.status != "ACTIVE"
            or row.auth_version != claims.auth_version
        ):
            raise unauthenticated()
        perms = _platform_permissions(s, row.role)
    return AuthenticatedUser(
        id=row.id,
        session_id=claims.session_id,
        tenant_id=None,
        kind="PLATFORM",
        username=row.username,
        display_name=row.display_name,
        roles=(row.role,),
        permissions=perms,
    )


# -------------------------------------------------------- refresh and logout


def refresh(tenant_id: uuid.UUID | None, raw_refresh: str | None) -> IssuedSession:
    """Rotate a refresh token. Reusing an already-used token revokes the session."""
    if not raw_refresh:
        raise unauthenticated()
    platform = tenant_id is None
    ctx = DbContext(scope=Scope.AUTH, tenant_id=tenant_id, actor_type=ActorType.ANON)
    idle, _ = _lifetimes(platform=platform)
    revoked_for_reuse = False
    result: IssuedSession | None = None

    with tenant_tx(ctx) as s:
        rt = s.execute(
            text(
                "SELECT rt.id, rt.used_at, rt.expires_at AS rt_expires, ss.id AS session_id, "
                "       ss.revoked_at, ss.expires_at, ss.idle_expires_at, "
                "       ss.tenant_user_id, ss.platform_user_id "
                "FROM kafium.refresh_tokens rt "
                "JOIN kafium.user_sessions ss ON ss.id = rt.session_id "
                "WHERE rt.token_hash = :h FOR UPDATE OF rt, ss"
            ),
            {"h": tokens.hash_token(raw_refresh)},
        ).one_or_none()
        now = _now()
        if rt is None or rt.revoked_at is not None:
            raise unauthenticated()
        if rt.used_at is not None:
            # Theft signal: a rotated token came back. Kill the whole session.
            s.execute(
                text(
                    "UPDATE kafium.user_sessions SET revoked_at = now(), "
                    "revoke_reason = 'refresh_reuse' WHERE id = :id"
                ),
                {"id": rt.session_id},
            )
            revoked_for_reuse = True
        elif rt.rt_expires <= now or rt.expires_at <= now or rt.idle_expires_at <= now:
            raise unauthenticated()
        else:
            if platform:
                user = s.execute(
                    text(
                        "SELECT id, username, display_name, status, auth_version, role "
                        "FROM kafium.platform_users WHERE id = :id"
                    ),
                    {"id": rt.platform_user_id},
                ).one()
            else:
                user = s.execute(
                    text(
                        "SELECT id, username, display_name, status, auth_version, kind "
                        "FROM kafium.tenant_users WHERE id = :id"
                    ),
                    {"id": rt.tenant_user_id},
                ).one()
            if user.status != "ACTIVE":
                raise unauthenticated()
            new_id, new_raw = _new_refresh_token(s, rt.session_id, tenant_id, rt.expires_at)
            s.execute(
                text(
                    "UPDATE kafium.refresh_tokens SET used_at = now(), replaced_by_id = :new "
                    "WHERE id = :id"
                ),
                {"new": new_id, "id": rt.id},
            )
            s.execute(
                text(
                    "UPDATE kafium.user_sessions SET last_seen_at = now(), "
                    "idle_expires_at = LEAST(:idle, expires_at) WHERE id = :id"
                ),
                {"idle": now + idle, "id": rt.session_id},
            )
            if platform:
                perms = _platform_permissions(s, user.role)
                roles: tuple[str, ...] = (user.role,)
                kind = "PLATFORM"
            else:
                roles, perms = (), frozenset()
                kind = user.kind
            access, access_age = tokens.issue_access_token(
                audience=tokens.AUD_PLATFORM if platform else tokens.AUD_TENANT,
                user_id=user.id,
                session_id=rt.session_id,
                tenant_id=tenant_id,
                kind=kind,
                auth_version=user.auth_version,
            )
            result = IssuedSession(
                user=AuthenticatedUser(
                    id=user.id,
                    session_id=rt.session_id,
                    tenant_id=tenant_id,
                    kind=kind,
                    username=user.username,
                    display_name=user.display_name,
                    roles=roles,
                    permissions=perms,
                ),
                access_token=access,
                access_max_age=access_age,
                refresh_token=new_raw,
                refresh_max_age=max(int((rt.expires_at - now).total_seconds()), 0),
            )

    if revoked_for_reuse or result is None:
        raise unauthenticated()
    if not platform:
        # Roles live behind tenant-scope RLS; load them in the tenant context.
        assert tenant_id is not None
        with tenant_tx(
            DbContext(
                scope=Scope.TENANT,
                tenant_id=tenant_id,
                actor_id=result.user.id,
                actor_type=ActorType.TENANT_USER,
            )
        ) as s:
            roles, perms = _tenant_permissions(s, result.user.id)
        result = IssuedSession(
            user=AuthenticatedUser(
                id=result.user.id,
                session_id=result.user.session_id,
                tenant_id=tenant_id,
                kind=result.user.kind,
                username=result.user.username,
                display_name=result.user.display_name,
                roles=roles,
                permissions=perms,
            ),
            access_token=result.access_token,
            access_max_age=result.access_max_age,
            refresh_token=result.refresh_token,
            refresh_max_age=result.refresh_max_age,
        )
    return result


def logout(user: AuthenticatedUser) -> None:
    if user.tenant_id is None:
        ctx = DbContext(scope=Scope.PLATFORM, actor_id=user.id, actor_type=ActorType.PLATFORM_USER)
    else:
        ctx = DbContext(
            scope=Scope.TENANT,
            tenant_id=user.tenant_id,
            actor_id=user.id,
            actor_type=ActorType.TENANT_USER,
        )
    with tenant_tx(ctx) as s:
        s.execute(
            text(
                "UPDATE kafium.user_sessions SET revoked_at = now(), revoke_reason = 'logout' "
                "WHERE id = :id AND revoked_at IS NULL"
            ),
            {"id": user.session_id},
        )


def tenant_context(user: AuthenticatedUser) -> DbContext:
    """The RLS context for an authenticated tenant request."""
    assert user.tenant_id is not None
    return DbContext(
        scope=Scope.TENANT,
        tenant_id=user.tenant_id,
        actor_id=user.id,
        actor_type=ActorType.TENANT_USER,
    )
