from __future__ import annotations

from datetime import date
from typing import Annotated, Literal

from fastapi import APIRouter, Depends, Header, Query

from app.core.tenant import CurrentTenant
from app.modules.identity.security import CsrfProtected, require_permission
from app.modules.identity.service import AuthenticatedUser
from app.modules.orders.service import parse_idempotency_key
from app.modules.reports import service
from app.modules.reports.schemas import (
    CashCloseIn,
    CashOpenIn,
    CashSessionOut,
    CashView,
    CustomerReport,
    SalesReport,
)

router = APIRouter(prefix="/api/v1/t/{slug}", tags=["reports"])

Reader = Annotated[AuthenticatedUser, Depends(require_permission("orders.read"))]
# Per-customer spending is personal data: it needs both permissions.
CustomerReader = Annotated[AuthenticatedUser, Depends(require_permission("customers.read"))]
Cashier = Annotated[AuthenticatedUser, Depends(require_permission("cash.manage"))]


@router.get("/reports/sales", response_model=SalesReport)
def get_sales_report(
    _: CurrentTenant,
    user: Reader,
    date_from: Annotated[date | None, Query(alias="from")] = None,
    date_to: Annotated[date | None, Query(alias="to")] = None,
    branch: Annotated[str | None, Query(max_length=32)] = None,
) -> SalesReport:
    return service.sales_report(user, date_from, date_to, branch)


@router.get("/cash", response_model=CashView)
def get_cash(
    _: CurrentTenant, user: Cashier, branch: Annotated[str, Query(min_length=1, max_length=32)]
) -> CashView:
    return service.cash_view(user, branch)


@router.post("/cash/open", response_model=CashSessionOut, status_code=201)
def post_cash_open(
    _: CurrentTenant,
    body: CashOpenIn,
    user: Cashier,
    __: CsrfProtected,
    idempotency_key: Annotated[str | None, Header(alias="Idempotency-Key")] = None,
) -> CashSessionOut:
    return service.open_cash(user, body, parse_idempotency_key(idempotency_key))


@router.post("/cash/{session_id}/close", response_model=CashSessionOut)
def post_cash_close(
    _: CurrentTenant,
    session_id: str,
    body: CashCloseIn,
    user: Cashier,
    __: CsrfProtected,
    idempotency_key: Annotated[str | None, Header(alias="Idempotency-Key")] = None,
) -> CashSessionOut:
    return service.close_cash(user, session_id, body, parse_idempotency_key(idempotency_key))


@router.get("/reports/customers", response_model=CustomerReport)
def get_customer_report(
    _: CurrentTenant,
    user: Reader,
    __: CustomerReader,
    date_from: Annotated[date | None, Query(alias="from")] = None,
    date_to: Annotated[date | None, Query(alias="to")] = None,
    branch: Annotated[str | None, Query(max_length=32)] = None,
    sort: Literal["spent", "visits"] = "spent",
) -> CustomerReport:
    return service.customer_report(user, date_from, date_to, branch, sort)
