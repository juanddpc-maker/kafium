"""Cafeteria settings: profile, colours and branches."""

from __future__ import annotations

import re

from pydantic import BaseModel, ConfigDict, Field, field_validator, model_validator

from app.modules.settings.maps_link import is_maps_link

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

# The 32 Mexican states and the time zone most of each one uses (suggested in
# the branch form; it can still be changed).
STATES: dict[str, str] = {
    "Aguascalientes": "America/Mexico_City",
    "Baja California": "America/Tijuana",
    "Baja California Sur": "America/Mazatlan",
    "Campeche": "America/Merida",
    "Chiapas": "America/Mexico_City",
    "Chihuahua": "America/Chihuahua",
    "Ciudad de México": "America/Mexico_City",
    "Coahuila": "America/Monterrey",
    "Colima": "America/Mexico_City",
    "Durango": "America/Monterrey",
    "Estado de México": "America/Mexico_City",
    "Guanajuato": "America/Mexico_City",
    "Guerrero": "America/Mexico_City",
    "Hidalgo": "America/Mexico_City",
    "Jalisco": "America/Mexico_City",
    "Michoacán": "America/Mexico_City",
    "Morelos": "America/Mexico_City",
    "Nayarit": "America/Mazatlan",
    "Nuevo León": "America/Monterrey",
    "Oaxaca": "America/Mexico_City",
    "Puebla": "America/Mexico_City",
    "Querétaro": "America/Mexico_City",
    "Quintana Roo": "America/Cancun",
    "San Luis Potosí": "America/Mexico_City",
    "Sinaloa": "America/Mazatlan",
    "Sonora": "America/Hermosillo",
    "Tabasco": "America/Mexico_City",
    "Tamaulipas": "America/Monterrey",
    "Tlaxcala": "America/Mexico_City",
    "Veracruz": "America/Mexico_City",
    "Yucatán": "America/Merida",
    "Zacatecas": "America/Mexico_City",
}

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


class BranchAddress(BaseModel):
    """A Mexican street address. Every part is optional; blanks are dropped."""

    model_config = ConfigDict(extra="forbid")

    street: str | None = Field(default=None, max_length=160)
    neighborhood: str | None = Field(default=None, max_length=120)
    postal_code: str | None = Field(default=None, max_length=5)
    city: str | None = Field(default=None, max_length=120)
    state: str | None = None
    references: str | None = Field(default=None, max_length=200)
    maps_url: str | None = Field(default=None, max_length=500)
    # The pin on the map (WGS84). Both or neither.
    lat: float | None = Field(default=None, ge=-90, le=90)
    lng: float | None = Field(default=None, ge=-180, le=180)

    @model_validator(mode="after")
    def _pin(self) -> BranchAddress:
        if (self.lat is None) != (self.lng is None):
            raise ValueError("a pin needs both latitude and longitude")
        return self

    _t = field_validator("street", "neighborhood", "city", "references")(_text)

    @field_validator("postal_code")
    @classmethod
    def _cp(cls, v: str | None) -> str | None:
        v = (v or "").strip()
        if v and not re.fullmatch(r"\d{5}", v):
            raise ValueError("a postal code has 5 digits")
        return v or None

    @field_validator("state")
    @classmethod
    def _state(cls, v: str | None) -> str | None:
        if v and v not in STATES:
            raise ValueError("unknown state")
        return v or None

    @field_validator("maps_url")
    @classmethod
    def _maps(cls, v: str | None) -> str | None:
        v = (v or "").strip()
        if v and not is_maps_link(v):
            raise ValueError("use a Google Maps link")
        return v or None


def _phone(v: str | None) -> str | None:
    """Ten digits (a +52 / 52 prefix is dropped)."""
    if v is None:
        return None
    digits = re.sub(r"\D", "", v)
    if digits.startswith("52") and len(digits) == 12:
        digits = digits[2:]
    if not digits:
        return None
    if len(digits) != 10:
        raise ValueError("a phone number has 10 digits")
    return digits


class BranchAdminOut(BaseModel):
    id: str
    code: str
    name: str
    time_zone: str
    is_active: bool
    version: int
    address: dict[str, str | float] = {}
    phone: str | None = None


class BranchIn(BaseModel):
    model_config = ConfigDict(extra="forbid")

    code: str = Field(min_length=1, max_length=32)
    name: str = Field(min_length=1, max_length=120)
    time_zone: str
    address: BranchAddress = Field(default_factory=BranchAddress)
    phone: str | None = Field(default=None, max_length=20)

    _t = field_validator("name")(_text)
    _z = field_validator("time_zone")(_zone)
    _p = field_validator("phone")(_phone)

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
    address: BranchAddress | None = None
    phone: str | None = Field(default=None, max_length=20)

    _t = field_validator("name")(_text)
    _z = field_validator("time_zone")(_zone)
    _p = field_validator("phone")(_phone)


class OnlineOrderingIn(BaseModel):
    model_config = ConfigDict(extra="forbid")

    enabled: bool


class MapsLinkIn(BaseModel):
    model_config = ConfigDict(extra="forbid")

    url: str = Field(min_length=10, max_length=500)


class MapsLinkOut(BaseModel):
    url: str
    lat: float | None
    lng: float | None
