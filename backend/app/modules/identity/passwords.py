"""Password hashing (Argon2id via argon2-cffi) and the password policy.

Passwords are NFKC-normalised before hashing, never logged and never returned.
"""

from __future__ import annotations

import unicodedata
from functools import lru_cache

from argon2 import PasswordHasher
from argon2.exceptions import InvalidHashError, VerificationError, VerifyMismatchError

from app.core.config import get_settings

STAFF_MIN_LENGTH = 10
CUSTOMER_MIN_LENGTH = 8
MAX_LENGTH = 128

# A short offline list of the most common passwords. The full ~100k list from
# docs/AUTHENTICATION.md §3 replaces this before staff can set their own
# passwords (invitations, Phase 2).
_COMMON = frozenset(
    {
        "123456",
        "12345678",
        "123456789",
        "1234567890",
        "12345678910",
        "password",
        "password1",
        "password123",
        "contrasena",
        "contraseña",
        "contraseña1",
        "qwerty",
        "qwerty123",
        "qwertyuiop",
        "abc123",
        "111111",
        "000000",
        "iloveyou",
        "admin",
        "admin123",
        "administrador",
        "welcome",
        "welcome1",
        "letmein",
        "football",
        "futbol",
        "mexico",
        "mexico123",
        "tequila",
        "cafe1234",
        "coffee123",
        "kafium",
        "kafium123",
    }
)


class PasswordPolicyError(ValueError):
    """Raised with a stable code when a new password breaks the policy."""

    def __init__(self, code: str) -> None:
        super().__init__(code)
        self.code = code


def normalize_password(password: str) -> str:
    return unicodedata.normalize("NFKC", password)


def check_policy(password: str, *, min_length: int = STAFF_MIN_LENGTH) -> None:
    pw = normalize_password(password)
    if len(pw) < min_length:
        raise PasswordPolicyError("auth.password.too_short")
    if len(pw) > MAX_LENGTH:
        raise PasswordPolicyError("auth.password.too_long")
    if pw.lower() in _COMMON:
        raise PasswordPolicyError("auth.password.too_common")


@lru_cache
def _hasher() -> PasswordHasher:
    s = get_settings()
    return PasswordHasher(
        time_cost=s.argon2_time_cost,
        memory_cost=s.argon2_memory_kib,
        parallelism=s.argon2_parallelism,
    )


def hash_password(password: str) -> str:
    return _hasher().hash(normalize_password(password))


@lru_cache
def _dummy_hash() -> str:
    # Verified against when the account doesn't exist, so a missing user takes
    # as long as a wrong password (no username enumeration by timing).
    return _hasher().hash("kafium-dummy-password-for-equal-timing")


def verify_password(stored_hash: str | None, password: str) -> bool:
    """Constant-work verification. ``stored_hash=None`` still runs Argon2."""
    try:
        return _hasher().verify(stored_hash or _dummy_hash(), normalize_password(password)) and (
            stored_hash is not None
        )
    except (VerifyMismatchError, VerificationError, InvalidHashError):
        return False


def needs_rehash(stored_hash: str) -> bool:
    try:
        return _hasher().check_needs_rehash(stored_hash)
    except InvalidHashError:
        return True
