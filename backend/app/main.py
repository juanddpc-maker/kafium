"""Kafium API entry point: ``uvicorn app.main:app``."""

from __future__ import annotations

import logging
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager

from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware
from starlette.types import ASGIApp, Message, Receive, Scope, Send

from app.core.config import Settings, get_settings
from app.core.errors import install_error_handlers
from app.core.logging import configure_logging
from app.core.middleware import RequestContextMiddleware
from app.modules import media_router
from app.modules.catalog.router import public_router as catalog_public_router
from app.modules.catalog.router import router as catalog_router
from app.modules.club.router import public_router as club_public_router
from app.modules.club.router import router as club_router
from app.modules.health.router import router as health_router
from app.modules.identity.router import control_router as auth_control_router
from app.modules.identity.router import tenant_router as auth_tenant_router
from app.modules.inventory.router import router as inventory_router
from app.modules.orders.router import (
    kitchen_router,
    orders_router,
    pos_router,
    public_orders_router,
    sales_router,
)
from app.modules.reports.router import router as reports_router
from app.modules.settings.router import router as settings_router
from app.modules.staff.router import router as staff_router
from app.modules.tenancy.admin_router import admin_router as tenancy_admin_router
from app.modules.tenancy.admin_router import control_router as tenancy_control_router
from app.modules.tenancy.router import router as tenancy_router

VERSION = "0.1.0"
log = logging.getLogger("kafium.app")

_SECURITY_HEADERS = [
    (b"x-content-type-options", b"nosniff"),
    (b"referrer-policy", b"strict-origin-when-cross-origin"),
    (b"x-frame-options", b"DENY"),
]


class SecurityHeadersMiddleware:
    def __init__(self, app: ASGIApp) -> None:
        self.app = app

    async def __call__(self, scope: Scope, receive: Receive, send: Send) -> None:
        async def send_wrapper(message: Message) -> None:
            if message["type"] == "http.response.start":
                existing = {k for k, _ in message.get("headers", [])}
                message["headers"] = list(message.get("headers", [])) + [
                    h for h in _SECURITY_HEADERS if h[0] not in existing
                ]
            await send(message)

        await self.app(scope, receive, send_wrapper if scope["type"] == "http" else send)


def create_app(settings: Settings | None = None) -> FastAPI:
    settings = settings or get_settings()  # raises ConfigurationError if unsafe
    configure_logging(settings.log_level)

    @asynccontextmanager
    async def lifespan(_: FastAPI) -> AsyncIterator[None]:
        log.info(
            "startup",
            extra={
                "app_env": settings.app_env.value,
                "database_mode": settings.database_mode.value if settings.database_mode else None,
                "database_host": settings.database_host,
                "storage_provider": settings.storage_provider.value
                if settings.storage_provider
                else None,
                "version": VERSION,
            },
        )
        yield

    app = FastAPI(
        title="Kafium API",
        version=VERSION,
        description="Kafium — Beyond the Cup. Coffee Business Management Platform.",
        lifespan=lifespan,
    )
    install_error_handlers(app)
    app.add_middleware(
        CORSMiddleware,
        allow_origins=settings.allowed_origin_list,
        allow_credentials=True,
        allow_methods=["GET", "POST", "PUT", "PATCH", "DELETE"],
        allow_headers=[
            "Content-Type",
            "X-CSRF-Token",
            "Idempotency-Key",
            "If-Match",
            "X-Request-ID",
        ],
        expose_headers=["X-Request-ID"],
    )
    app.add_middleware(SecurityHeadersMiddleware)
    app.add_middleware(RequestContextMiddleware)

    app.include_router(health_router)
    app.include_router(tenancy_router)
    app.include_router(auth_tenant_router)
    app.include_router(auth_control_router)
    app.include_router(tenancy_admin_router)
    app.include_router(tenancy_control_router)
    app.include_router(catalog_router)
    app.include_router(catalog_public_router)
    app.include_router(pos_router)
    app.include_router(kitchen_router)
    app.include_router(sales_router)
    app.include_router(orders_router)
    app.include_router(public_orders_router)
    app.include_router(club_router)
    app.include_router(settings_router)
    app.include_router(reports_router)
    app.include_router(inventory_router)
    app.include_router(staff_router)
    app.include_router(club_public_router)
    app.include_router(media_router.router)
    return app


app = create_app()
