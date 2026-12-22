from __future__ import annotations

from app.core.db import DbContext, Scope, tenant_tx
from app.core.errors import ProblemError
from app.core.tenant import ResolvedTenant
from app.modules.tenancy import repository
from app.modules.tenancy.schemas import (
    BranchOut,
    BrandingOut,
    LocaleSettingsOut,
    PublicTenantProfile,
)


def get_public_profile(tenant: ResolvedTenant) -> PublicTenantProfile:
    with tenant_tx(DbContext(scope=Scope.PUBLIC, tenant_id=tenant.id)) as session:
        row, settings, branding, branches = repository.get_profile_rows(session, tenant.id)
        if row is None or settings is None or branding is None:
            # A tenant without settings/branding is incomplete: treat as unavailable.
            raise ProblemError(
                403, "tenant.unavailable", "This cafeteria is not available right now"
            )
        return PublicTenantProfile(
            slug=row.slug,
            commercial_name=row.commercial_name,
            branding=BrandingOut(
                color_primary=branding.color_primary,
                color_secondary=branding.color_secondary,
                color_accent=branding.color_accent,
                color_background=branding.color_background,
                tagline=branding.tagline,
            ),
            settings=LocaleSettingsOut(
                currency=settings.currency,
                default_locale=settings.default_locale,
                enabled_locales=settings.enabled_locales,
                time_zone=settings.time_zone,
            ),
            branches=[
                BranchOut(
                    code=b.code,
                    name=b.name,
                    time_zone=b.time_zone,
                    address={k: v for k, v in (b.address or {}).items() if v not in (None, "")},
                    phone=b.phone,
                )
                for b in branches
            ],
        )
