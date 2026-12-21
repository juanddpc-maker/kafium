from __future__ import annotations

import re
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field, field_validator

from app.modules.catalog.schemas import I18nText


def normalize_phone(raw: str | None) -> str | None:
    """Mexican numbers by default: 10 digits -> +52XXXXXXXXXX. Others need +country."""
    if raw is None or not raw.strip():
        return None
    has_plus = raw.strip().startswith("+")
    digits = re.sub(r"\D", "", raw)
    if not has_plus and len(digits) == 10:
        return f"+52{digits}"
    if not has_plus and len(digits) == 12 and digits.startswith("52"):
        return f"+{digits}"
    if has_plus and 8 <= len(digits) <= 15 and not digits.startswith("0"):
        return f"+{digits}"
    raise ValueError("invalid phone")


def normalize_email(raw: str | None) -> str | None:
    if raw is None or not raw.strip():
        return None
    email = raw.strip().lower()
    if len(email) > 254 or not re.fullmatch(r"[^@\s]+@[^@\s]+\.[^@\s]+", email):
        raise ValueError("invalid email")
    return email


class _CustomerFields(BaseModel):
    model_config = ConfigDict(extra="forbid")

    phone: str | None = Field(default=None, max_length=30)
    email: str | None = Field(default=None, max_length=254)

    @field_validator("phone")
    @classmethod
    def _phone(cls, v: str | None) -> str | None:
        return normalize_phone(v)

    @field_validator("email")
    @classmethod
    def _email(cls, v: str | None) -> str | None:
        return normalize_email(v)


class CustomerIn(_CustomerFields):
    display_name: str = Field(min_length=1, max_length=80)
    marketing_opt_in: bool = False

    @field_validator("display_name")
    @classmethod
    def _name(cls, v: str) -> str:
        v = " ".join(v.split())
        if not v:
            raise ValueError("name required")
        return v


class CustomerPatch(_CustomerFields):
    version: int = Field(ge=1)
    display_name: str | None = Field(default=None, min_length=1, max_length=80)
    marketing_opt_in: bool | None = None
    status: Literal["ACTIVE", "BLOCKED"] | None = None

    @field_validator("display_name")
    @classmethod
    def _name(cls, v: str | None) -> str | None:
        if v is None:
            return None
        v = " ".join(v.split())
        if not v:
            raise ValueError("name required")
        return v


class CustomerOut(BaseModel):
    id: str
    customer_code: str
    display_name: str
    phone: str | None
    email: str | None
    marketing_opt_in: bool
    status: str
    balance_stamps: int
    lifetime_stamps: int
    rewards_redeemed: int
    has_card_link: bool
    version: int
    created_at: str


class LoyaltyEntry(BaseModel):
    type: str
    stamps: int
    reason: str | None
    order_number: int | None
    at: str


class CustomerDetail(CustomerOut):
    history: list[LoyaltyEntry]


class CreatedCustomer(BaseModel):
    customer: CustomerOut
    card_token: str


class CardLinkOut(BaseModel):
    card_token: str


class AdjustIn(BaseModel):
    model_config = ConfigDict(extra="forbid")

    stamps: int = Field(ge=-50, le=50)
    reason: str = Field(min_length=1, max_length=200)

    @field_validator("stamps")
    @classmethod
    def _nonzero(cls, v: int) -> int:
        if v == 0:
            raise ValueError("stamps must not be zero")
        return v

    @field_validator("reason")
    @classmethod
    def _reason(cls, v: str) -> str:
        v = v.strip()
        if not v:
            raise ValueError("reason required")
        return v


class LoyaltySettingsOut(BaseModel):
    is_active: bool
    stamps_required: int
    reward: dict[str, str]
    version: int


class LoyaltySettingsIn(BaseModel):
    model_config = ConfigDict(extra="forbid")

    version: int = Field(ge=1)
    is_active: bool
    stamps_required: int = Field(ge=2, le=50)
    reward: I18nText


class PublicClub(BaseModel):
    is_active: bool
    stamps_required: int
    reward: dict[str, str]


class CardHistoryEntry(BaseModel):
    type: str
    stamps: int
    at: str


class PublicCard(BaseModel):
    first_name: str
    customer_code: str
    balance_stamps: int
    rewards_redeemed: int
    stamps_required: int
    reward: dict[str, str]
    history: list[CardHistoryEntry]


class CardLookupIn(BaseModel):
    model_config = ConfigDict(extra="forbid")

    token: str = Field(min_length=20, max_length=100)
