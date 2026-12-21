"""Database engine and the only sanctioned way to open a transaction.

Row Level Security reads the request context from transaction-local settings
(``app.scope``, ``app.tenant_id``, ...). ``tenant_tx(ctx)`` opens a transaction
and sets them as its first statement with ``set_config(..., true)``, so they
vanish at COMMIT/ROLLBACK and can never leak to the next user of a pooled
connection. Session-level ``SET`` is never used.

The engine connects as ``kafium_app``: not a superuser, no BYPASSRLS, owns no
tables. A query outside ``tenant_tx`` has no context, so RLS returns no rows.
"""

from __future__ import annotations

import uuid
from collections.abc import Iterator
from contextlib import contextmanager
from dataclasses import dataclass
from enum import StrEnum
from functools import lru_cache

from sqlalchemy import Engine, create_engine, text
from sqlalchemy.orm import Session, sessionmaker

from app.core.config import get_settings


class Scope(StrEnum):
    TENANT = "tenant"  # authenticated tenant staff/customer/device
    PUBLIC = "public"  # unauthenticated reads of one tenant's public data (menu)
    AUTH = "auth"  # login / recovery flows: identity tables only
    PLATFORM = "platform"  # Kafium Control
    SYSTEM = "system"  # jobs and the dev seeder; still one tenant at a time


class ActorType(StrEnum):
    TENANT_USER = "TENANT_USER"
    PLATFORM_USER = "PLATFORM_USER"
    DEVICE = "DEVICE"
    CUSTOMER = "CUSTOMER"
    ANON = "ANON"
    SYSTEM = "SYSTEM"


@dataclass(frozen=True, slots=True)
class DbContext:
    scope: Scope
    tenant_id: uuid.UUID | None = None
    actor_id: uuid.UUID | None = None
    actor_type: ActorType = ActorType.ANON
    customer_id: uuid.UUID | None = None

    def as_params(self) -> dict[str, str]:
        return {
            "scope": self.scope.value,
            "tenant_id": str(self.tenant_id) if self.tenant_id else "",
            "actor_id": str(self.actor_id) if self.actor_id else "",
            "actor_type": self.actor_type.value,
            "customer_id": str(self.customer_id) if self.customer_id else "",
        }


_SET_CONTEXT = text(
    "SELECT set_config('app.scope', :scope, true),"
    " set_config('app.tenant_id', :tenant_id, true),"
    " set_config('app.actor_id', :actor_id, true),"
    " set_config('app.actor_type', :actor_type, true),"
    " set_config('app.customer_id', :customer_id, true)"
)


def build_engine(url: str, **kwargs: object) -> Engine:
    # prepare_threshold=None: no server-side prepared statements, required by
    # Supabase's transaction-mode pooler and harmless locally.
    return create_engine(
        url,
        pool_pre_ping=True,
        connect_args={"prepare_threshold": None, "application_name": "kafium-api"},
        **kwargs,
    )


@lru_cache
def get_engine() -> Engine:
    return build_engine(get_settings().app_database_url())


@lru_cache
def _session_factory() -> sessionmaker[Session]:
    return sessionmaker(bind=get_engine(), expire_on_commit=False)


@contextmanager
def tenant_tx(ctx: DbContext, engine: Engine | None = None) -> Iterator[Session]:
    """Open one transaction with the RLS context applied. Commits on success."""
    factory = _session_factory() if engine is None else sessionmaker(bind=engine)
    with factory() as session, session.begin():
        session.execute(_SET_CONTEXT, ctx.as_params())
        yield session
