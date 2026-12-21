from __future__ import annotations

import logging
from typing import Any

from fastapi import APIRouter
from fastapi.responses import JSONResponse
from sqlalchemy import text

from app.core.config import get_settings
from app.core.db import get_engine
from app.core.errors import problem_response
from app.core.migrations import MigrationError, discover, status_from_applied

router = APIRouter(tags=["health"])
log = logging.getLogger("kafium.health")


@router.api_route("/health", methods=["GET", "HEAD"])
def health() -> dict[str, str]:
    """Liveness: the process is up. Never touches the database."""
    return {"status": "ok", "service": "kafium-api"}


# HEAD is supported too: uptime monitors and wait tools often probe with HEAD.
@router.api_route("/ready", methods=["GET", "HEAD"], responses={503: {"description": "Not ready"}})
def ready() -> JSONResponse:
    """Readiness: database reachable as kafium_app and every migration applied."""
    settings = get_settings()
    checks: dict[str, Any] = {}
    problems: list[str] = []

    try:
        with get_engine().connect() as conn:
            conn.execute(text("SET LOCAL statement_timeout = '2s'"))
            conn.execute(text("SELECT 1"))
            rows = conn.execute(
                text("SELECT filename, checksum FROM kafium_meta.schema_migrations")
            ).all()
        checks["database"] = "ok"
    except Exception as exc:
        log.warning("ready_db_failed", extra={"error": type(exc).__name__})
        checks["database"] = "unreachable"
        problems.append("database")
        rows = None

    if rows is not None:
        try:
            st = status_from_applied(discover(settings.migrations_dir), dict(rows))
            checks["migrations"] = {"applied": len(st.applied), "pending": st.pending}
            if not st.is_current:
                problems.append("migrations")
        except MigrationError as exc:
            checks["migrations"] = {"error": str(exc)}
            problems.append("migrations")

    if settings.storage_provider == "local":
        ok = settings.storage_root.is_dir()
        checks["storage"] = "ok" if ok else "missing"
        if not ok:
            problems.append("storage")

    if problems:
        return problem_response(
            503,
            "server.not_ready",
            "Service not ready",
            detail=", ".join(problems),
            headers={"Retry-After": "5"},
            extra={"checks": checks},
        )
    return JSONResponse({"status": "ready", "checks": checks})
