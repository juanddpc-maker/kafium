from __future__ import annotations

from pydantic import BaseModel


class BrandingOut(BaseModel):
    color_primary: str
    color_secondary: str
    color_accent: str
    color_background: str
    tagline: dict[str, str]


class LocaleSettingsOut(BaseModel):
    currency: str
    default_locale: str
    enabled_locales: list[str]
    time_zone: str


class BranchOut(BaseModel):
    code: str
    name: str
    time_zone: str


class PublicTenantProfile(BaseModel):
    slug: str
    commercial_name: str
    branding: BrandingOut
    settings: LocaleSettingsOut
    branches: list[BranchOut]


class AdminOverview(BaseModel):
    commercial_name: str
    branches: list[BranchOut]
    staff_count: int


class ControlTenantOut(BaseModel):
    slug: str
    commercial_name: str
    status: str
    created_at: str
