"""Sales reports and corte de caja."""

from __future__ import annotations

from datetime import datetime

from pydantic import BaseModel, ConfigDict, Field, field_validator


class Totals(BaseModel):
    orders: int
    sales_minor: int
    avg_ticket_minor: int
    discount_minor: int
    tax_minor: int
    items: int


class DayRow(BaseModel):
    date: str
    orders: int
    sales_minor: int


class HourRow(BaseModel):
    hour: int
    orders: int
    sales_minor: int


class ProductRow(BaseModel):
    name: dict[str, str]
    variant: dict[str, str] | None = None
    quantity: int
    sales_minor: int


class OptionRow(BaseModel):
    name: dict[str, str]
    quantity: int
    sales_minor: int


class MethodRow(BaseModel):
    method: str
    orders: int
    total_minor: int


class SalesReport(BaseModel):
    currency: str
    date_from: str
    date_to: str
    branch_code: str | None
    totals: Totals
    by_day: list[DayRow]
    by_hour: list[HourRow]
    by_product: list[ProductRow]
    by_option: list[OptionRow]
    by_method: list[MethodRow]


class CashSessionOut(BaseModel):
    id: str
    branch_code: str
    branch_name: str
    status: str
    opened_at: datetime
    opened_by: str | None
    opening_float_minor: int
    closed_at: datetime | None
    closed_by: str | None
    # While open these are live; when closed they are what was frozen at close.
    cash_sales_minor: int
    card_sales_minor: int
    orders_count: int
    expected_minor: int
    counted_minor: int | None
    difference_minor: int | None
    note: str | None


class CashView(BaseModel):
    currency: str
    open: CashSessionOut | None
    recent: list[CashSessionOut]


class CashOpenIn(BaseModel):
    model_config = ConfigDict(extra="forbid")

    branch_code: str = Field(min_length=1, max_length=32)
    opening_float_minor: int = Field(ge=0, le=100_000_000)


class CashCloseIn(BaseModel):
    model_config = ConfigDict(extra="forbid")

    counted_minor: int = Field(ge=0, le=100_000_000)
    note: str | None = Field(default=None, max_length=300)

    @field_validator("note")
    @classmethod
    def _clean(cls, v: str | None) -> str | None:
        if v is None:
            return None
        v = " ".join(v.split())
        return v or None
