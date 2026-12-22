"""Cafeteria settings: profile, colours and branches."""

from __future__ import annotations

import re

from pydantic import BaseModel, ConfigDict, Field, field_validator

# Time zones a Mexican cafeteria can pick (IANA names).
TIME_ZONES = (
    "America/Tijuana",
    "America/Hermosillo",
    "America/Mazatlan",
    "America/Chihuahua",
    "America/Mexico_City",
    "America/Monterrey",
    "America/Merida",
    "America/Cancun",
)

_HEX = re.compile(r"^#[0-9A-Fa-f]{6}$")
_CODE = re.compile(r"^[a-z0-9](?:[a-z0-9-]{0,30}[a-z0-9])?$")


def _text(v: str | None) -> str | None:
    if v is None:
        return None
    v = " ".join(v.split())
    return v or None


def _zone(v: str | None) -> str | None:
    if v is not None and v not in TIME_ZONES:
        raise ValueError("unknown time zone")
    return v


class Colors(BaseModel):
    model_config = ConfigDict(extra="forbid")

    primary: str
    secondary: str
    accent: str
    background: str

    @field_validator("primary", "secondary", "accent", "background")
    @classmethod
    def _hex(cls, v: str) -> str:
        if not _HEX.match(v):
            raise ValueError("colour must look like #A1B2C3")
        return v.upper()


class SettingsOut(BaseModel):
    slug: str
    commercial_name: str
    tagline: dict[str, str]
    time_zone: str
    colors: Colors
    version: int
    online_ordering_enabled: bool = False
    time_zones: list[str] = list(TIME_ZONES)


class SettingsIn(BaseModel):
    model_config = ConfigDict(extra="forbid")

    version: int = Field(ge=1)
    commercial_name: str = Field(min_length=1, max_length=120)
    tagline_es: str | None = Field(default=None, max_length=160)
    tagline_en: str | None = Field(default=None, max_length=160)
    time_zone: str
    colors: Colors

    _t = field_validator("commercial_name", "tagline_es", "tagline_en")(_text)
    _z = field_validator("time_zone")(_zone)


class BranchAdminOut(BaseModel):
    id: str
    code: str
    name: str
    time_zone: str
    is_active: bool
    version: int


class BranchIn(BaseModel):
    model_config = ConfigDict(extra="forbid")

    code: str = Field(min_length=1, max_length=32)
    name: str = Field(min_length=1, max_length=120)
    time_zone: str

    _t = field_validator("name")(_text)
    _z = field_validator("time_zone")(_zone)

    @field_validator("code")
    @classmethod
    def _code(cls, v: str) -> str:
        v = v.strip().lower()
        if not _CODE.match(v):
            raise ValueError("use lowercase letters, numbers and dashes")
        return v


class BranchPatch(BaseModel):
    model_config = ConfigDict(extra="forbid")

    version: int = Field(ge=1)
    name: str | None = Field(default=None, min_length=1, max_length=120)
    time_zone: str | None = None
    is_active: bool | None = None

    _t = field_validator("name")(_text)
    _z = field_validator("time_zone")(_zone)


class OnlineOrderingIn(BaseModel):
    model_config = ConfigDict(extra="forbid")

    enabled: bool
