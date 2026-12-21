from __future__ import annotations

import io
import json
import logging

from app.core.logging import REDACTED, JsonFormatter, is_sensitive_key, redact, redact_text


def _emit(msg: str, **extra) -> dict:
    stream = io.StringIO()
    handler = logging.StreamHandler(stream)
    handler.setFormatter(JsonFormatter())
    logger = logging.getLogger("test.redaction")
    logger.handlers[:] = [handler]
    logger.propagate = False
    logger.warning(msg, extra=extra)
    return json.loads(stream.getvalue())


def test_sensitive_keys_are_redacted_in_log_records() -> None:
    record = _emit(
        "login attempt",
        password="hunter2-secret",
        pin="123456",
        refresh_token="abc",
        username="admin",
        nested={"api_key": "zzz", "ok": 1},
    )
    raw = json.dumps(record)
    for secret in ("hunter2-secret", "123456", "abc", "zzz"):
        assert secret not in raw
    assert record["password"] == REDACTED
    assert record["username"] == "admin"
    assert record["nested"] == {"api_key": REDACTED, "ok": 1}


def test_credentials_inside_urls_are_redacted() -> None:
    record = _emit("connecting to postgresql+psycopg://kafium_app:s3cr3t@localhost:5432/db")
    assert "s3cr3t" not in record["msg"]
    assert "kafium_app:[REDACTED]@localhost" in record["msg"]
    assert redact_text("https://example.com/path") == "https://example.com/path"


def test_key_classifier() -> None:
    for key in (
        "password",
        "new_password",
        "X-CSRF-Token",
        "employee_pin",
        "sig",
        "AUTH_SIGNING_KEY",
    ):
        assert is_sensitive_key(key), key
    for key in ("design", "spinner", "pinned_branch", "keyboard_layout", "username", "status"):
        assert not is_sensitive_key(key), key


def test_redact_handles_lists() -> None:
    assert redact([{"token": "x"}, "postgresql://u:p@h/db"]) == [
        {"token": REDACTED},
        f"postgresql://u:{REDACTED}@h/db",
    ]
