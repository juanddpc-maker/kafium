from __future__ import annotations

from datetime import datetime
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field, field_validator

PaymentMethod = Literal["CASH", "CARD"]
FulfillmentStatus = Literal["PENDING", "PREPARING", "READY", "COMPLETED"]


def _clean(v: str | None) -> str | None:
    if v is None:
        return None
    v = v.strip()
    return v or None


class OrderLineIn(BaseModel):
    model_config = ConfigDict(extra="forbid")

    product_id: str
    quantity: int = Field(ge=1, le=99)
    # The size, for products sold in sizes; the default size when left out.
    variant_id: str | None = None
    # Chosen extras (milk, syrups…); prices come from the catalog.
    option_ids: list[str] = Field(default_factory=list, max_length=20)
    # Free text for the barista, e.g. "sin canela".
    note: str | None = Field(default=None, max_length=140)

    _note = field_validator("note")(_clean)


class PaymentIn(BaseModel):
    model_config = ConfigDict(extra="forbid")

    method: PaymentMethod
    # Cash handed over by the customer; change is computed by the API.
    tendered_minor: int | None = Field(default=None, ge=0, le=100_000_000)
    # Card voucher / authorisation reference. Never a card number.
    reference: str | None = Field(default=None, max_length=40)

    _ref = field_validator("reference")(_clean)


class PosOrderIn(BaseModel):
    """Client sends products and quantities only; the API prices everything."""

    model_config = ConfigDict(extra="forbid")

    branch_code: str = Field(min_length=1, max_length=32)
    fulfillment_type: Literal["DINE_IN", "TAKEAWAY"] = "TAKEAWAY"
    customer_label: str | None = Field(default=None, max_length=40)
    notes: str | None = Field(default=None, max_length=300)
    items: list[OrderLineIn] = Field(min_length=1, max_length=50)
    payment: PaymentIn
    # Club: the customer earns stamps; with redeem_reward one eligible item is free.
    customer_id: str | None = None
    redeem_reward: bool = False

    _label = field_validator("customer_label", "notes")(_clean)


class OnlineOrderIn(BaseModel):
    """An order from the customer's link: products only, paid at the counter."""

    model_config = ConfigDict(extra="forbid")

    branch_code: str = Field(min_length=1, max_length=32)
    # The name the barista calls out. Required: it is how the order is picked up.
    customer_label: str = Field(min_length=1, max_length=40)
    notes: str | None = Field(default=None, max_length=300)
    items: list[OrderLineIn] = Field(min_length=1, max_length=20)
    # Left out: as soon as possible.
    pickup_at: datetime | None = None

    _notes = field_validator("notes")(_clean)

    @field_validator("customer_label")
    @classmethod
    def _name(cls, v: str) -> str:
        v = " ".join(v.split())
        if not v:
            raise ValueError("a name is required")
        return v


class OnlineOrderPlaced(BaseModel):
    number: int
    # Shown once: the customer's private link to follow the order.
    tracking_token: str


class TrackedOrder(BaseModel):
    number: int
    branch_name: str
    branch_address: dict[str, str | float] = {}
    branch_phone: str | None = None
    customer_label: str | None
    order_status: str
    payment_status: str
    fulfillment_status: str
    currency: str
    total_minor: int
    items: list[OrderItemOut]
    placed_at: datetime
    pickup_at: datetime | None
    ready_at: datetime | None


class OnlineStatus(BaseModel):
    enabled: bool
    branches: list[dict[str, str]]


class ChargeIn(BaseModel):
    """Charging an online order at pickup."""

    model_config = ConfigDict(extra="forbid")

    payment: PaymentIn
    version: int = Field(ge=1)


class CancelIn(BaseModel):
    model_config = ConfigDict(extra="forbid")

    version: int = Field(ge=1)


class StatusChangeIn(BaseModel):
    model_config = ConfigDict(extra="forbid")

    to: Literal["PREPARING", "READY", "COMPLETED"]
    version: int = Field(ge=1)


class OrderItemModifierOut(BaseModel):
    group: dict[str, str]
    name: dict[str, str]
    price_delta_minor: int


class OrderItemOut(BaseModel):
    name: dict[str, str]
    variant: dict[str, str] | None = None
    quantity: int
    unit_price_minor: int
    modifiers_total_minor: int = 0
    line_total_minor: int
    modifiers: list[OrderItemModifierOut] = []
    note: str | None = None


class PaymentOut(BaseModel):
    method: PaymentMethod
    amount_minor: int
    tendered_minor: int | None
    change_minor: int


class OrderCustomer(BaseModel):
    id: str
    display_name: str
    customer_code: str
    balance_stamps: int


class OrderOut(BaseModel):
    id: str
    number: int
    branch_code: str
    branch_name: str
    business_date: str
    fulfillment_type: str
    fulfillment_status: str
    customer_label: str | None
    notes: str | None
    currency: str
    subtotal_minor: int
    discount_minor: int
    tax_minor: int
    total_minor: int
    customer: OrderCustomer | None = None
    stamps_earned: int = 0
    reward_redeemed: bool = False
    items: list[OrderItemOut]
    payment: PaymentOut | None
    placed_at: str
    version: int
    source: str = "POS"
    payment_status: str = "PAID"
    order_status: str = "PLACED"
    pickup_at: str | None = None


class MethodTotal(BaseModel):
    method: PaymentMethod
    orders: int
    total_minor: int


class SalesToday(BaseModel):
    business_date: str
    currency: str
    orders: int
    sales_minor: int
    avg_ticket_minor: int
    by_method: list[MethodTotal]
    club_members: int
    recent: list[OrderOut]


class RepeatLine(BaseModel):
    """One line of a past order, with the ids the POS needs to add it again."""

    product_id: str
    name: dict[str, str]
    variant_id: str | None = None
    variant: dict[str, str] | None = None
    quantity: int
    option_ids: list[str]
    options: list[dict[str, str]]
    note: str | None
    line_total_minor: int


class RecentOrder(BaseModel):
    id: str
    number: int
    placed_at: str
    branch_name: str
    total_minor: int
    reward_redeemed: bool
    lines: list[RepeatLine]


class FavouriteProduct(BaseModel):
    product_id: str
    name: dict[str, str]
    quantity: int


class CustomerActivity(BaseModel):
    """What the cashier sees after picking a customer at the POS."""

    visits: int
    spent_minor: int
    avg_ticket_minor: int
    last_visit_at: str | None
    # Full cards redeemed so far, and when the last one was.
    rewards_redeemed: int = 0
    last_reward_at: str | None = None
    # "Usually comes on …": most frequent weekday (0 = Monday) and part of day.
    usual_weekday: int | None = None
    usual_daypart: str | None = None
    favourites: list[FavouriteProduct]
    recent: list[RecentOrder]


class OrderRow(BaseModel):
    """One line of the orders list (Pedidos)."""

    id: str
    number: int
    branch_code: str
    branch_name: str
    business_date: str
    placed_at: str
    fulfillment_status: str
    order_status: str
    customer_name: str | None
    customer_code: str | None
    customer_label: str | None
    items: int
    total_minor: int
    method: PaymentMethod | None
    tendered_minor: int | None
    change_minor: int
    cashier: str | None


class OrderList(BaseModel):
    date_from: str
    date_to: str
    today: str
    # A cashier (pos.access without orders.read) only sees today's orders.
    today_only: bool
    currency: str
    count: int
    total_minor: int
    orders: list[OrderRow]
    has_more: bool


class TimelineEntry(BaseModel):
    machine: str
    from_status: str | None
    to_status: str
    at: str
    by: str | None


class OrderDetail(BaseModel):
    order: OrderOut
    order_status: str
    cashier: str | None
    timeline: list[TimelineEntry]


class CustomerHabits(BaseModel):
    """When a customer usually comes, from their paid orders (cafeteria's time zone)."""

    orders: int
    # Monday first, as in Mexico's calendars.
    by_weekday: list[int]
    # morning < 12:00, afternoon 12:00-17:59, evening 18:00 on.
    by_daypart: dict[str, int]
    # Last 12 months, oldest first: "YYYY-MM" and orders.
    by_month: list[tuple[str, int]]
    top_weekday: int | None
    top_daypart: str | None
    currency: str = "MXN"
    # The year shown (None = all time) and the years with orders, newest first.
    year: int | None = None
    years: list[int] = []
    spent_minor: int = 0
    # Full cards redeemed so far, and when the last one was.
    rewards_redeemed: int = 0
    last_reward_at: str | None = None
