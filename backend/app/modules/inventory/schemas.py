"""Basic inventory: supplies, stock per branch and the movement ledger."""

from __future__ import annotations

from datetime import datetime
from decimal import Decimal
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field, field_validator

Unit = Literal["g", "kg", "ml", "l", "pz"]
Qty = Decimal


def _clean(v: str | None) -> str | None:
    if v is None:
        return None
    v = " ".join(v.split())
    return v or None


class SupplyIn(BaseModel):
    model_config = ConfigDict(extra="forbid")

    name: str = Field(min_length=1, max_length=80)
    unit: Unit
    min_stock: Qty = Field(default=Decimal(0), ge=0, le=Decimal("99999999"), decimal_places=3)

    _n = field_validator("name")(_clean)


class SupplyPatch(BaseModel):
    model_config = ConfigDict(extra="forbid")

    version: int = Field(ge=1)
    name: str | None = Field(default=None, min_length=1, max_length=80)
    min_stock: Qty | None = Field(default=None, ge=0, le=Decimal("99999999"), decimal_places=3)

    _n = field_validator("name")(_clean)


class StockRow(BaseModel):
    id: str
    name: str
    unit: str
    min_stock: Decimal
    stock: Decimal
    is_low: bool
    last_cost_minor: int | None
    last_movement_at: datetime | None
    version: int


class StockView(BaseModel):
    branch_code: str
    currency: str
    supplies: list[StockRow]


class MovementIn(BaseModel):
    model_config = ConfigDict(extra="forbid")

    branch_code: str = Field(min_length=1, max_length=32)
    supply_id: str
    kind: Literal["RECEIPT", "WASTE", "COUNT"]
    # RECEIPT/WASTE: how much came in or was thrown away (> 0). COUNT: what is there (≥ 0).
    quantity: Qty = Field(ge=0, le=Decimal("99999999"), decimal_places=3)
    unit_cost_minor: int | None = Field(default=None, ge=0, le=100_000_000)
    reason: str | None = Field(default=None, max_length=200)

    _r = field_validator("reason")(_clean)


class MovementOut(BaseModel):
    id: str
    supply_name: str
    unit: str
    branch_code: str
    kind: str
    quantity_delta: Decimal
    counted_quantity: Decimal | None
    unit_cost_minor: int | None
    reason: str | None
    created_by: str | None
    created_at: datetime
