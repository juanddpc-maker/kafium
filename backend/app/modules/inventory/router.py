from __future__ import annotations

from typing import Annotated

from fastapi import APIRouter, Depends, Header, Query, Response

from app.core.tenant import CurrentTenant
from app.modules.identity.security import CsrfProtected, require_permission
from app.modules.identity.service import AuthenticatedUser
from app.modules.inventory import service
from app.modules.inventory.schemas import (
    MovementIn,
    MovementOut,
    StockView,
    SupplyIn,
    SupplyPatch,
)
from app.modules.orders.service import parse_idempotency_key

router = APIRouter(prefix="/api/v1/t/{slug}/inventory", tags=["inventory"])

Reader = Annotated[AuthenticatedUser, Depends(require_permission("inventory.read"))]
Writer = Annotated[AuthenticatedUser, Depends(require_permission("inventory.write"))]
Branch = Annotated[str, Query(min_length=1, max_length=32)]


@router.get("", response_model=StockView)
def get_stock(_: CurrentTenant, user: Reader, branch: Branch) -> StockView:
    return service.stock_view(user, branch)


@router.get("/movements", response_model=list[MovementOut])
def get_movements(_: CurrentTenant, user: Reader, branch: Branch) -> list[MovementOut]:
    return service.list_movements(user, branch)


@router.post("/supplies", status_code=201)
def post_supply(_: CurrentTenant, body: SupplyIn, user: Writer, __: CsrfProtected) -> dict:
    return {"id": service.create_supply(user, body)}


@router.patch("/supplies/{supply_id}", status_code=204)
def patch_supply(
    _: CurrentTenant, supply_id: str, body: SupplyPatch, user: Writer, __: CsrfProtected
) -> Response:
    service.update_supply(user, supply_id, body)
    return Response(status_code=204)


@router.post("/supplies/{supply_id}/archive", status_code=204)
def archive_supply(_: CurrentTenant, supply_id: str, user: Writer, __: CsrfProtected) -> Response:
    service.archive_supply(user, supply_id)
    return Response(status_code=204)


@router.post("/movements", response_model=MovementOut, status_code=201)
def post_movement(
    _: CurrentTenant,
    body: MovementIn,
    user: Writer,
    __: CsrfProtected,
    response: Response,
    idempotency_key: Annotated[str | None, Header(alias="Idempotency-Key")] = None,
) -> MovementOut:
    movement, replayed = service.record_movement(user, body, parse_idempotency_key(idempotency_key))
    if replayed:
        response.status_code = 200
        response.headers["Idempotent-Replayed"] = "true"
    return movement
