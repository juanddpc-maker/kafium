"""Authenticated tenancy endpoints: the cafeteria admin overview and the
Kafium Control tenant list. Each one checks a permission in the API."""

from __future__ import annotations

from typing import Annotated

from fastapi import APIRouter, Depends
from sqlalchemy import text

from app.core.db import ActorType, DbContext, Scope, tenant_tx
from app.core.tenant import CurrentTenant
from app.modules.identity.security import require_permission, require_platform_permission
from app.modules.identity.service import AuthenticatedUser
from app.modules.tenancy.schemas import AdminOverview, BranchOut, ControlTenantOut

admin_router = APIRouter(prefix="/api/v1/t/{slug}/admin", tags=["tenancy"])
control_router = APIRouter(prefix="/api/v1/control", tags=["tenancy (control)"])


@admin_router.get("/overview", response_model=AdminOverview)
def admin_overview(
    tenant: CurrentTenant,
    user: Annotated[AuthenticatedUser, Depends(require_permission("admin.dashboard.read"))],
) -> AdminOverview:
    ctx = DbContext(
        scope=Scope.TENANT, tenant_id=tenant.id, actor_id=user.id, actor_type=ActorType.TENANT_USER
    )
    with tenant_tx(ctx) as s:
        name = s.execute(text("SELECT commercial_name FROM kafium.tenants")).scalar_one()
        branches = s.execute(
            text(
                "SELECT code, name, time_zone FROM kafium.branches "
                "WHERE archived_at IS NULL ORDER BY name"
            )
        ).all()
        staff = s.execute(
            text("SELECT count(*) FROM kafium.tenant_users WHERE kind = 'STAFF'")
        ).scalar_one()
    return AdminOverview(
        commercial_name=name,
        branches=[BranchOut(code=b.code, name=b.name, time_zone=b.time_zone) for b in branches],
        staff_count=staff,
    )


@control_router.get("/tenants", response_model=list[ControlTenantOut])
def control_tenants(
    user: Annotated[
        AuthenticatedUser, Depends(require_platform_permission("control.tenants.read"))
    ],
) -> list[ControlTenantOut]:
    ctx = DbContext(scope=Scope.PLATFORM, actor_id=user.id, actor_type=ActorType.PLATFORM_USER)
    with tenant_tx(ctx) as s:
        rows = s.execute(
            text(
                "SELECT slug, commercial_name, status, created_at FROM kafium.tenants "
                "ORDER BY commercial_name"
            )
        ).all()
    return [
        ControlTenantOut(
            slug=r.slug,
            commercial_name=r.commercial_name,
            status=r.status,
            created_at=r.created_at.isoformat(),
        )
        for r in rows
    ]
