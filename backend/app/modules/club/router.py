from __future__ import annotations

from typing import Annotated

from fastapi import APIRouter, Depends, Header, Query

from app.core.tenant import CurrentTenant
from app.modules.club import service
from app.modules.club.schemas import (
    AdjustIn,
    CardLinkOut,
    CardLookupIn,
    CreatedCustomer,
    CustomerDetail,
    CustomerIn,
    CustomerOut,
    CustomerPatch,
    LoyaltySettingsIn,
    LoyaltySettingsOut,
    PublicCard,
    PublicClub,
)
from app.modules.identity.security import CsrfProtected, require_permission
from app.modules.identity.service import AuthenticatedUser
from app.modules.orders.service import parse_idempotency_key

router = APIRouter(prefix="/api/v1/t/{slug}", tags=["club"])
public_router = APIRouter(prefix="/api/v1/t/{slug}/public/club", tags=["club"])

Reader = Annotated[AuthenticatedUser, Depends(require_permission("customers.read"))]
Writer = Annotated[AuthenticatedUser, Depends(require_permission("customers.write"))]
Adjuster = Annotated[AuthenticatedUser, Depends(require_permission("loyalty.adjust"))]


@router.get("/customers", response_model=list[CustomerOut])
def search(
    _: CurrentTenant, user: Reader, q: Annotated[str | None, Query(max_length=80)] = None
) -> list[CustomerOut]:
    return service.search_customers(user, q)


@router.post("/customers", response_model=CreatedCustomer, status_code=201)
def create(_: CurrentTenant, body: CustomerIn, user: Writer, __: CsrfProtected) -> CreatedCustomer:
    return service.create_customer(user, body)


@router.get("/customers/{customer_id}", response_model=CustomerDetail)
def detail(_: CurrentTenant, customer_id: str, user: Reader) -> CustomerDetail:
    return service.customer_detail(user, customer_id)


@router.patch("/customers/{customer_id}", response_model=CustomerOut)
def update(
    _: CurrentTenant, customer_id: str, body: CustomerPatch, user: Writer, __: CsrfProtected
) -> CustomerOut:
    return service.update_customer(user, customer_id, body)


@router.post("/customers/{customer_id}/card-link", response_model=CardLinkOut)
def card_link(_: CurrentTenant, customer_id: str, user: Writer, __: CsrfProtected) -> CardLinkOut:
    return CardLinkOut(card_token=service.issue_card_link(user, customer_id))


@router.post("/customers/{customer_id}/adjust", response_model=CustomerOut)
def adjust(
    _: CurrentTenant,
    customer_id: str,
    body: AdjustIn,
    user: Adjuster,
    __: CsrfProtected,
    idempotency_key: Annotated[str | None, Header(alias="Idempotency-Key")] = None,
) -> CustomerOut:
    key = parse_idempotency_key(idempotency_key)
    return service.adjust_stamps(user, customer_id, body, key)


@router.get("/loyalty/settings", response_model=LoyaltySettingsOut)
def get_settings(_: CurrentTenant, user: Reader) -> LoyaltySettingsOut:
    return service.get_settings(user)


@router.put("/loyalty/settings", response_model=LoyaltySettingsOut)
def put_settings(
    _: CurrentTenant, body: LoyaltySettingsIn, user: Adjuster, __: CsrfProtected
) -> LoyaltySettingsOut:
    return service.update_settings(user, body)


@public_router.get("", response_model=PublicClub)
def club(tenant: CurrentTenant) -> PublicClub:
    return service.public_club(tenant.id)


@public_router.post("/card", response_model=PublicCard)
def card(tenant: CurrentTenant, body: CardLookupIn) -> PublicCard:
    # POST with the token in the body (and in the page's #fragment), so the
    # secret never lands in access logs or browser history on a server.
    return service.public_card(tenant.id, body.token)
