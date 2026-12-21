"""Test configuration.

Tests always run with APP_ENV=test against the kafium_test database, never
kafium_dev. Integration tests (tests/integration) need the Docker services from
compose.yaml; scripts/test.ps1 starts them first.
"""

from __future__ import annotations

import os

os.environ["APP_ENV"] = "test"
os.environ["LOCAL_DATABASE_NAME"] = "kafium_test"
os.environ.setdefault("LOG_LEVEL", "WARNING")
# Cheap Argon2 in tests; real cost comes from .env / the server.
os.environ["ARGON2_TIME_COST"] = "1"
os.environ["ARGON2_MEMORY_KIB"] = "8192"

import pytest


def pytest_collection_modifyitems(items: list[pytest.Item]) -> None:
    for item in items:
        if "/integration/" in str(item.path).replace("\\", "/"):
            item.add_marker(pytest.mark.integration)
