"""Tenant resolution: path slug -> tenant, before any RLS context exists."""

from __future__ import annotations

import re
import uuid
from dataclasses import dataclass
from typing import Annotated

from fastapi import Depends, Path
from sqlalchemy import text

from app.core.db import DbContext, Scope, tenant_tx
from app.core.errors import ProblemError

SLUG_PATTERN = r"^[a-z0-9](?:[a-z0-9-]{1,38}[a-z0-9])$"
_SLUG = re.compile(SLUG_PATTERN)


@dataclass(frozen=True, slots=True)
class ResolvedTenant:
    id: uuid.UUID
    slug: str
    status: str


def _not_found() -> ProblemError:
    return ProblemError(404, "tenant.not_found", "Tenant not found")


def resolve_tenant(slug: Annotated[str, Path(max_length=40)]) -> ResolvedTenant:
    slug = slug.lower()
    if not _SLUG.match(slug):
        raise _not_found()
    # No context: the security-definer function is the only thing that can see tenants.
    with tenant_tx(DbContext(scope=Scope.PUBLIC)) as session:
        row = session.execute(
            text("SELECT id, slug, status FROM kafium_private.resolve_tenant(:slug)"),
            {"slug": slug},
        ).one_or_none()
        moved_to = (
            session.execute(
                text("SELECT kafium_private.resolve_slug_alias(:slug)"), {"slug": slug}
            ).scalar_one()
            if row is None
            else None
        )
    if row is None and moved_to:
        # An old address (changed in Kafium Control): the caller follows the new one.
        raise ProblemError(
            404,
            "tenant.moved",
            "This cafeteria has a new address",
            detail=moved_to,
            headers={"X-Kafium-Tenant-Slug": moved_to},
        )
    if row is None:
        raise _not_found()
    if row.status != "ACTIVE":
        raise ProblemError(403, "tenant.unavailable", "This cafeteria is not available right now")
    return ResolvedTenant(id=row.id, slug=row.slug, status=row.status)


CurrentTenant = Annotated[ResolvedTenant, Depends(resolve_tenant)]
