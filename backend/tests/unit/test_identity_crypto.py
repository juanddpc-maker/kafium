"""Password hashing, password policy and token helpers (no database)."""

from __future__ import annotations

import uuid
from datetime import UTC, datetime, timedelta

import jwt
import pytest

from app.modules.identity import passwords, tokens
from app.modules.identity.service import normalize_username


def test_hash_is_argon2id_and_verifies() -> None:
    h = passwords.hash_password("Correct-Horse-9")
    assert h.startswith("$argon2id$")
    assert "Correct-Horse-9" not in h
    assert passwords.verify_password(h, "Correct-Horse-9")
    assert not passwords.verify_password(h, "correct-horse-9")


def test_missing_hash_never_verifies() -> None:
    assert passwords.verify_password(None, "anything-at-all") is False


def test_password_is_unicode_normalised() -> None:
    h = passwords.hash_password("Café-Origen-1")  # composed é
    assert passwords.verify_password(h, "Cafe\u0301-Origen-1")  # decomposed é


def test_garbage_hash_is_rejected_not_raised() -> None:
    assert passwords.verify_password("not-a-hash", "whatever") is False


@pytest.mark.parametrize(
    ("password", "code"),
    [
        ("short", "auth.password.too_short"),
        ("x" * 129, "auth.password.too_long"),
        ("Password123", "auth.password.too_common"),
        ("1234567890", "auth.password.too_common"),
    ],
)
def test_policy_rejects(password: str, code: str) -> None:
    with pytest.raises(passwords.PasswordPolicyError) as exc:
        passwords.check_policy(password)
    assert exc.value.code == code


def test_policy_accepts_a_long_passphrase() -> None:
    passwords.check_policy("un cafecito por la mañana")


def test_username_normalisation() -> None:
    assert normalize_username("  Admin ") == "admin"


def _issue(audience: str = tokens.AUD_TENANT, **overrides) -> str:
    args = {
        "audience": audience,
        "user_id": uuid.uuid4(),
        "session_id": uuid.uuid4(),
        "tenant_id": uuid.uuid4(),
        "kind": "STAFF",
        "auth_version": 1,
    }
    args.update(overrides)
    return tokens.issue_access_token(**args)[0]


def test_access_token_round_trip_has_no_permissions() -> None:
    uid, sid, tid = uuid.uuid4(), uuid.uuid4(), uuid.uuid4()
    token = _issue(user_id=uid, session_id=sid, tenant_id=tid)
    claims = tokens.decode_access_token(token, audience=tokens.AUD_TENANT)
    assert claims is not None
    assert (claims.user_id, claims.session_id, claims.tenant_id) == (uid, sid, tid)
    payload = jwt.decode(token, options={"verify_signature": False})
    assert "permissions" not in payload and "roles" not in payload


def test_access_token_wrong_audience_is_rejected() -> None:
    token = _issue(audience=tokens.AUD_PLATFORM)
    assert tokens.decode_access_token(token, audience=tokens.AUD_TENANT) is None


def test_expired_access_token_is_rejected() -> None:
    token = _issue(now=datetime.now(UTC) - timedelta(hours=2))
    assert tokens.decode_access_token(token, audience=tokens.AUD_TENANT) is None


def test_tampered_or_foreign_tokens_are_rejected() -> None:
    token = _issue()
    assert tokens.decode_access_token(token[:-2] + "xx", audience=tokens.AUD_TENANT) is None
    forged = jwt.encode(
        {"sub": str(uuid.uuid4()), "aud": "tenant", "iss": "kafium"},
        "not-the-key-not-the-key-not-the-key",
        algorithm="HS256",
        headers={"kid": "k1"},
    )
    assert tokens.decode_access_token(forged, audience=tokens.AUD_TENANT) is None
    none_alg = jwt.encode({"sub": "x"}, key="", algorithm="none")
    assert tokens.decode_access_token(none_alg, audience=tokens.AUD_TENANT) is None


def test_token_hash_is_sha256_and_opaque_tokens_are_unique() -> None:
    a, b = tokens.new_opaque_token(), tokens.new_opaque_token()
    assert a != b and len(a) >= 43
    assert len(tokens.hash_token(a)) == 32
