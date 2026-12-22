"""Sales reports and corte de caja."""

from __future__ import annotations

from datetime import date, datetime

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
    # Manager corrections added after the close (append-only).
    corrections_minor: int = 0
    corrections_count: int = 0
    adjusted_difference_minor: int | None = None


class CashView(BaseModel):
    currency: str
    open: CashSessionOut | None
    recent: list[CashSessionOut]


class CashHistory(BaseModel):
    currency: str
    date_from: date
    date_to: date
    sessions: list[CashSessionOut]
    truncated: bool
    counted_minor: int
    expected_minor: int
    difference_minor: int
    adjusted_difference_minor: int


class CashCorrectionOut(BaseModel):
    id: str
    amount_minor: int
    reason: str
    created_at: datetime
    created_by: str | None


class CashCorrectionIn(BaseModel):
    model_config = ConfigDict(extra="forbid")

    amount_minor: int = Field(ge=-100_000_000, le=100_000_000)
    reason: str = Field(min_length=3, max_length=300)

    @field_validator("reason")
    @classmethod
    def _clean(cls, v: str) -> str:
        v = " ".join(v.split())
        if len(v) < 3:
            raise ValueError("reason is required")
        return v


class CashOrderRow(BaseModel):
    id: str
    order_number: int
    status: str
    paid_at: datetime
    cash_minor: int
    card_minor: int


class CashSessionDetail(BaseModel):
    currency: str
    session: CashSessionOut
    orders: list[CashOrderRow]
    corrections: list[CashCorrectionOut]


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


class CustomerSummary(BaseModel):
    sales_minor: int
    club_sales_minor: int  # sales where a Club customer was chosen
    club_orders: int
    customers: int  # Club customers who bought in the period
    new_customers: int  # first purchase ever in the period
    returning_customers: int  # bought before the period too
    rewards_redeemed: int  # full cards redeemed in the period


class CustomerRow(BaseModel):
    id: str
    name: str
    code: str
    visits: int
    spent_minor: int
    avg_ticket_minor: int
    monthly_avg_minor: int
    visits_per_month: float
    first_visit: str
    last_visit: str
    favourite: dict[str, str] | None
    balance_stamps: int
    rewards_in_period: int  # full cards redeemed in the period
    rewards_redeemed: int  # full cards redeemed ever


class InactiveRow(BaseModel):
    id: str
    name: str
    code: str
    last_visit: str
    days_away: int
    lifetime_spent_minor: int
    lifetime_visits: int


class CustomerReport(BaseModel):
    date_from: str
    date_to: str
    currency: str
    summary: CustomerSummary
    top: list[CustomerRow]
    inactive: list[InactiveRow]
