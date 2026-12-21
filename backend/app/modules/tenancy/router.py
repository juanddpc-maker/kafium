from __future__ import annotations

from fastapi import APIRouter

from app.core.tenant import CurrentTenant
from app.modules.tenancy import service
from app.modules.tenancy.schemas import PublicTenantProfile

router = APIRouter(prefix="/api/v1/t/{slug}/public", tags=["tenancy"])


@router.get("/profile", response_model=PublicTenantProfile)
def public_profile(tenant: CurrentTenant) -> PublicTenantProfile:
    """Public, unauthenticated tenant profile: name, branding, locale, branches."""
    return service.get_public_profile(tenant)
