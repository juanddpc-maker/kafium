from __future__ import annotations

import re
from datetime import datetime
from typing import Any, Literal

from pydantic import BaseModel, ConfigDict, Field, field_validator

from app.modules.settings.schemas import TIME_ZONES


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
    address: dict[str, str | float] = {}
    phone: str | None = None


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


_COLOR = re.compile(r"^#[0-9A-Fa-f]{6}$")


class NewColors(BaseModel):
    primary: str = "#2B211C"
    secondary: str = "#F4EDE4"
    accent: str = "#C08A5B"
    background: str = "#FBF7F2"

    @field_validator("primary", "secondary", "accent", "background")
    @classmethod
    def _hex(cls, v: str) -> str:
        if not _COLOR.match(v):
            raise ValueError("colour must look like #A1B2C3")
        return v.upper()


def _clean_name(v: str | None) -> str | None:
    if v is None:
        return None
    v = " ".join(v.split())
    if not v:
        raise ValueError("required")
    return v


class ControlTenantIn(BaseModel):
    model_config = ConfigDict(extra="forbid")

    commercial_name: str = Field(min_length=1, max_length=120)
    legal_name: str | None = Field(default=None, max_length=200)
    slug: str = Field(min_length=3, max_length=40)
    time_zone: str = "America/Tijuana"
    branch_name: str = Field(min_length=1, max_length=80)
    branch_code: str | None = Field(default=None, max_length=32)
    owner_display_name: str = Field(min_length=1, max_length=120)
    owner_username: str = Field(min_length=3, max_length=64)
    colors: NewColors = Field(default_factory=NewColors)

    _n = field_validator("commercial_name", "legal_name", "branch_name", "owner_display_name")(
        _clean_name
    )

    @field_validator("time_zone")
    @classmethod
    def _tz(cls, v: str) -> str:
        if v not in TIME_ZONES:
            raise ValueError("unknown time zone")
        return v

    @field_validator("branch_code")
    @classmethod
    def _code(cls, v: str | None) -> str | None:
        if v is None or not v.strip():
            return None
        v = v.strip().lower()
        if not re.match(r"^[a-z0-9](?:[a-z0-9-]{0,30}[a-z0-9])?$", v):
            raise ValueError("use lowercase letters, numbers and dashes")
        return v


class ControlTenantPatch(BaseModel):
    model_config = ConfigDict(extra="forbid")

    commercial_name: str | None = Field(default=None, min_length=1, max_length=120)
    legal_name: str | None = Field(default=None, min_length=1, max_length=200)

    _n = field_validator("commercial_name", "legal_name")(_clean_name)


class ControlSlugIn(BaseModel):
    model_config = ConfigDict(extra="forbid")

    new_slug: str = Field(min_length=3, max_length=40)
    confirm_slug: str = Field(max_length=40)


class ControlTenantStatusIn(BaseModel):
    model_config = ConfigDict(extra="forbid")

    status: Literal["ACTIVE", "SUSPENDED", "ARCHIVED"]
    reason: str | None = Field(default=None, max_length=200)
    confirm_slug: str | None = Field(default=None, max_length=40)

    @field_validator("reason")
    @classmethod
    def _r(cls, v: str | None) -> str | None:
        return " ".join(v.split()) or None if v else None


class SlugCheck(BaseModel):
    slug: str
    available: bool
    reason: str | None = None


class NewTenantResult(BaseModel):
    slug: str
    owner_username: str
    # Shown once to the platform user; never stored in clear.
    temporary_password: str


class PasswordResetResult(BaseModel):
    username: str
    temporary_password: str


class ControlPersonIn(BaseModel):
    model_config = ConfigDict(extra="forbid")

    display_name: str = Field(min_length=1, max_length=120)
    username: str = Field(min_length=3, max_length=64)
    role: Literal["owner", "administrator"]

    _n = field_validator("display_name")(_clean_name)


class ControlPersonPatch(BaseModel):
    model_config = ConfigDict(extra="forbid")

    display_name: str | None = Field(default=None, min_length=1, max_length=120)
    role: Literal["owner", "administrator"] | None = None
    is_active: bool | None = None

    _n = field_validator("display_name")(_clean_name)


class TenantPerson(BaseModel):
    username: str
    display_name: str | None
    role: str
    status: str
    last_login_at: datetime | None


class AuditEntry(BaseModel):
    action: str
    details: dict[str, Any]
    at: datetime
    by: str | None


class ControlTenantDetail(BaseModel):
    slug: str
    old_slugs: list[str]
    legal_name: str
    commercial_name: str
    status: str
    suspended_reason: str | None
    created_at: datetime
    time_zone: str | None
    currency: str | None
    branches: list[dict[str, str]]
    people: list[TenantPerson]
    staff_count: int
    customer_count: int
    order_count: int
    audit: list[AuditEntry]
