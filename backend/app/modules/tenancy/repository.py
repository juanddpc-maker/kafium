from __future__ import annotations

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.modules.tenancy.models import Branch, Tenant, TenantBranding, TenantSettings


# RLS already limits every query to the tenant in the transaction context; the
# explicit tenant filters below are the API-layer half of defence in depth.
def get_profile_rows(
    session: Session, tenant_id
) -> tuple[Tenant | None, TenantSettings | None, TenantBranding | None, list[Branch]]:
    tenant = session.get(Tenant, tenant_id)
    settings = session.get(TenantSettings, tenant_id)
    branding = session.get(TenantBranding, tenant_id)
    branches = list(
        session.scalars(
            select(Branch)
            .where(Branch.tenant_id == tenant_id, Branch.archived_at.is_(None))
            .order_by(Branch.name)
        )
    )
    return tenant, settings, branding, branches
