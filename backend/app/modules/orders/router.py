from __future__ import annotations

import datetime as dt
from typing import Annotated

from fastapi import APIRouter, Depends, Header, Query, Response

from app.core.errors import ProblemError
from app.core.tenant import CurrentTenant
from app.modules.identity.security import CsrfProtected, TenantUser, require_permission
from app.modules.identity.service import AuthenticatedUser
from app.modules.orders import history, service
from app.modules.orders.schemas import (
    CustomerActivity,
    CustomerHabits,
    OrderDetail,
    OrderList,
    OrderOut,
    PosOrderIn,
    SalesToday,
    StatusChangeIn,
)

pos_router = APIRouter(prefix="/api/v1/t/{slug}/pos", tags=["orders"])
kitchen_router = APIRouter(prefix="/api/v1/t/{slug}/kitchen", tags=["orders"])
sales_router = APIRouter(prefix="/api/v1/t/{slug}/sales", tags=["orders"])
orders_router = APIRouter(prefix="/api/v1/t/{slug}/orders", tags=["orders"])

Cashier = Annotated[AuthenticatedUser, Depends(require_permission("pos.access"))]
Kitchen = Annotated[AuthenticatedUser, Depends(require_permission("kitchen.access"))]
SalesReader = Annotated[AuthenticatedUser, Depends(require_permission("orders.read"))]


def _order_viewer(user: TenantUser) -> AuthenticatedUser:
    """orders.read sees every date; pos.access alone sees today (enforced in history)."""
    if not (user.has("orders.read") or user.has("pos.access")):
        raise ProblemError(403, "auth.forbidden", "You don't have permission to do this")
    return user


OrderViewer = Annotated[AuthenticatedUser, Depends(_order_viewer)]
CustomerReader = Annotated[AuthenticatedUser, Depends(require_permission("customers.read"))]


@pos_router.post("/orders", response_model=OrderOut, status_code=201)
def place_order(
    _: CurrentTenant,
    body: PosOrderIn,
    user: Cashier,
    __: CsrfProtected,
    response: Response,
    idempotency_key: Annotated[str | None, Header(alias="Idempotency-Key")] = None,
) -> OrderOut:
    key = service.parse_idempotency_key(idempotency_key)
    order, created = service.place_pos_order(user, body, key)
    if not created:
        response.status_code = 200
        response.headers["Idempotent-Replayed"] = "true"
    return order


@pos_router.get("/customers/{customer_id}/activity", response_model=CustomerActivity)
def customer_activity(_: CurrentTenant, customer_id: str, user: Cashier) -> CustomerActivity:
    return service.customer_activity(user, customer_id)


@kitchen_router.get("/orders", response_model=list[OrderOut])
def kitchen_orders(
    _: CurrentTenant, user: Kitchen, branch: Annotated[str, Query(max_length=32)]
) -> list[OrderOut]:
    return service.kitchen_orders(user, branch)


@kitchen_router.post("/orders/{order_id}/status", response_model=OrderOut)
def advance_order(
    _: CurrentTenant, order_id: str, body: StatusChangeIn, user: Kitchen, __: CsrfProtected
) -> OrderOut:
    return service.advance_order(user, order_id, body)


@sales_router.get("/today", response_model=SalesToday)
def sales_today(_: CurrentTenant, user: SalesReader) -> SalesToday:
    return service.sales_today(user)


@orders_router.get("", response_model=OrderList)
def list_orders(
    _: CurrentTenant,
    user: OrderViewer,
    date_from: Annotated[dt.date | None, Query(alias="from")] = None,
    date_to: Annotated[dt.date | None, Query(alias="to")] = None,
    branch: Annotated[str | None, Query(max_length=32)] = None,
    q: Annotated[str | None, Query(max_length=80)] = None,
    status: history.StatusFilter | None = None,
    method: history.MethodFilter | None = None,
    customer: Annotated[str | None, Query(max_length=40)] = None,
    page: Annotated[int, Query(ge=1, le=1000)] = 1,
) -> OrderList:
    return history.list_orders(user, date_from, date_to, branch, q, status, method, customer, page)


@orders_router.get("/customer-habits/{customer_id}", response_model=CustomerHabits)
def customer_habits(
    _: CurrentTenant,
    customer_id: str,
    user: CustomerReader,
    year: Annotated[int | None, Query(ge=2000, le=2100)] = None,
) -> CustomerHabits:
    return service.customer_habits(user, customer_id, year)


@orders_router.get("/{order_id}", response_model=OrderDetail)
def order_detail(_: CurrentTenant, order_id: str, user: OrderViewer) -> OrderDetail:
    return history.order_detail(user, order_id)
