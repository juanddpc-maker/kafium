"""Authenticated tenancy endpoints: the cafeteria admin overview and the
Kafium Control tenant list. Each one checks a permission in the API."""

from __future__ import annotations

from typing import Annotated

from fastapi import APIRouter, Depends, Query
from sqlalchemy import text

from app.core.db import ActorType, DbContext, Scope, tenant_tx
from app.core.tenant import CurrentTenant
from app.modules.identity.security import (
    CsrfProtected,
    require_permission,
    require_platform_permission,
)
from app.modules.identity.service import AuthenticatedUser
from app.modules.tenancy import control
from app.modules.tenancy.schemas import (
    AdminOverview,
    BranchOut,
    ControlPersonIn,
    ControlPersonPatch,
    ControlSlugIn,
    ControlTenantDetail,
    ControlTenantIn,
    ControlTenantOut,
    ControlTenantPatch,
    ControlTenantStatusIn,
    NewTenantResult,
    PasswordResetResult,
    SlugCheck,
)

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


ControlReader = Annotated[
    AuthenticatedUser, Depends(require_platform_permission("control.tenants.read"))
]
ControlWriter = Annotated[
    AuthenticatedUser, Depends(require_platform_permission("control.tenants.write"))
]


@control_router.get("/tenants/slug-check", response_model=SlugCheck)
def slug_check(
    user: ControlWriter, slug: Annotated[str, Query(min_length=1, max_length=40)]
) -> SlugCheck:
    return control.check_slug(user, slug)


@control_router.post("/tenants", response_model=NewTenantResult, status_code=201)
def create_tenant(body: ControlTenantIn, user: ControlWriter, _: CsrfProtected) -> NewTenantResult:
    """New cafeteria with its first branch and owner. The temporary password is shown once."""
    return control.create_tenant(user, body)


@control_router.get("/tenants/{slug}", response_model=ControlTenantDetail)
def tenant_detail(slug: str, user: ControlReader) -> ControlTenantDetail:
    return control.tenant_detail(user, slug)


@control_router.patch("/tenants/{slug}", response_model=ControlTenantDetail)
def update_tenant(
    slug: str, body: ControlTenantPatch, user: ControlWriter, _: CsrfProtected
) -> ControlTenantDetail:
    return control.update_tenant(user, slug, body)


@control_router.post("/tenants/{slug}/slug", response_model=ControlTenantDetail)
def change_slug(
    slug: str, body: ControlSlugIn, user: ControlWriter, _: CsrfProtected
) -> ControlTenantDetail:
    """New address (current one typed back); the old one keeps redirecting."""
    return control.change_slug(user, slug, body)


@control_router.post("/tenants/{slug}/status", response_model=ControlTenantDetail)
def change_status(
    slug: str, body: ControlTenantStatusIn, user: ControlWriter, _: CsrfProtected
) -> ControlTenantDetail:
    """Suspend, reactivate, archive (slug typed back) or restore. Never deletes."""
    return control.change_status(user, slug, body)


@control_router.post(
    "/tenants/{slug}/people/{username}/reset-password", response_model=PasswordResetResult
)
def reset_password(
    slug: str, username: str, user: ControlWriter, _: CsrfProtected
) -> PasswordResetResult:
    return control.reset_owner_password(user, slug, username)


@control_router.post("/tenants/{slug}/people", response_model=PasswordResetResult, status_code=201)
def add_person(
    slug: str, body: ControlPersonIn, user: ControlWriter, _: CsrfProtected
) -> PasswordResetResult:
    """A new owner or administrator; the temporary password is shown once."""
    return control.add_person(user, slug, body)


@control_router.patch("/tenants/{slug}/people/{username}", response_model=ControlTenantDetail)
def update_person(
    slug: str, username: str, body: ControlPersonPatch, user: ControlWriter, _: CsrfProtected
) -> ControlTenantDetail:
    """Rename, owner/administrator, deactivate or reactivate. Never deletes."""
    return control.update_person(user, slug, username, body)
