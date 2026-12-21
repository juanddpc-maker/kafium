"""Access tokens (JWT, HS256), opaque refresh/CSRF tokens and their hashes."""

from __future__ import annotations

import hashlib
import hmac
import secrets
import uuid
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta

import jwt

from app.core.config import get_settings

ISSUER = "kafium"
AUD_TENANT = "tenant"
AUD_PLATFORM = "platform"
_KID_CURRENT = "k1"
_KID_PREVIOUS = "k0"


@dataclass(frozen=True, slots=True)
class AccessClaims:
    user_id: uuid.UUID
    session_id: uuid.UUID
    tenant_id: uuid.UUID | None
    kind: str
    auth_version: int


def _keys() -> dict[str, str]:
    s = get_settings()
    assert s.auth_signing_key is not None
    keys = {_KID_CURRENT: s.auth_signing_key.get_secret_value()}
    if s.auth_signing_key_previous is not None:
        keys[_KID_PREVIOUS] = s.auth_signing_key_previous.get_secret_value()
    return keys


def issue_access_token(
    *,
    audience: str,
    user_id: uuid.UUID,
    session_id: uuid.UUID,
    tenant_id: uuid.UUID | None,
    kind: str,
    auth_version: int,
    now: datetime | None = None,
) -> tuple[str, int]:
    """Returns (token, max_age_seconds). No roles or permissions in the token."""
    now = now or datetime.now(UTC)
    minutes = get_settings().auth_access_token_minutes
    payload = {
        "iss": ISSUER,
        "aud": audience,
        "sub": str(user_id),
        "sid": str(session_id),
        "tid": str(tenant_id) if tenant_id else None,
        "kind": kind,
        "av": auth_version,
        "iat": int(now.timestamp()),
        "exp": int((now + timedelta(minutes=minutes)).timestamp()),
    }
    token = jwt.encode(
        payload, _keys()[_KID_CURRENT], algorithm="HS256", headers={"kid": _KID_CURRENT}
    )
    return token, minutes * 60


def decode_access_token(token: str, *, audience: str) -> AccessClaims | None:
    """Verified claims, or None for anything invalid, expired or of another audience."""
    try:
        kid = jwt.get_unverified_header(token).get("kid")
        key = _keys().get(kid or "")
        if key is None:
            return None
        data = jwt.decode(
            token,
            key,
            algorithms=["HS256"],
            audience=audience,
            issuer=ISSUER,
            options={"require": ["exp", "iat", "sub", "sid", "aud", "iss"]},
        )
        return AccessClaims(
            user_id=uuid.UUID(data["sub"]),
            session_id=uuid.UUID(data["sid"]),
            tenant_id=uuid.UUID(data["tid"]) if data.get("tid") else None,
            kind=str(data.get("kind", "")),
            auth_version=int(data.get("av", 0)),
        )
    except (jwt.PyJWTError, ValueError, KeyError, TypeError):
        return None


def new_opaque_token() -> str:
    return secrets.token_urlsafe(32)


def hash_token(raw: str) -> bytes:
    """SHA-256 is right for 256-bit random tokens (no brute force possible)."""
    return hashlib.sha256(raw.encode()).digest()


def identifier_hash(*parts: str) -> bytes:
    """HMAC of a login identifier, so login_attempts never stores usernames."""
    s = get_settings()
    assert s.auth_signing_key is not None
    msg = "\x1f".join(parts).encode()
    return hmac.new(s.auth_signing_key.get_secret_value().encode(), msg, hashlib.sha256).digest()
