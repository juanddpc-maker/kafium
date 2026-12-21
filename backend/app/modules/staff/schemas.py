"""Staff accounts of one cafeteria. Passwords are only ever accepted, never returned."""

from __future__ import annotations

from datetime import datetime

from pydantic import BaseModel, ConfigDict, Field, field_validator


def _name(v: str | None) -> str | None:
    if v is None:
        return None
    v = " ".join(v.split())
    if not v:
        raise ValueError("name required")
    return v


class RoleOut(BaseModel):
    key: str
    name: dict[str, str]


class StaffOut(BaseModel):
    id: str
    username: str
    display_name: str | None
    role: str | None
    is_active: bool
    last_login_at: datetime | None
    is_me: bool


class StaffList(BaseModel):
    staff: list[StaffOut]
    roles: list[RoleOut]


class StaffIn(BaseModel):
    model_config = ConfigDict(extra="forbid")

    username: str = Field(min_length=3, max_length=64)
    display_name: str = Field(min_length=1, max_length=120)
    role: str = Field(min_length=2, max_length=40)
    password: str = Field(min_length=1, max_length=256)

    _n = field_validator("display_name")(_name)


class StaffPatch(BaseModel):
    model_config = ConfigDict(extra="forbid")

    display_name: str | None = Field(default=None, min_length=1, max_length=120)
    role: str | None = Field(default=None, min_length=2, max_length=40)
    is_active: bool | None = None

    _n = field_validator("display_name")(_name)


class PasswordIn(BaseModel):
    model_config = ConfigDict(extra="forbid")

    password: str = Field(min_length=1, max_length=256)
