from __future__ import annotations

from typing import Annotated

from fastapi import APIRouter, Depends, Response

from app.core.tenant import CurrentTenant
from app.modules.identity.security import CsrfProtected, require_permission
from app.modules.identity.service import AuthenticatedUser
from app.modules.staff import service
from app.modules.staff.schemas import PasswordIn, StaffIn, StaffList, StaffPatch

router = APIRouter(prefix="/api/v1/t/{slug}/staff", tags=["staff"])

Manager = Annotated[AuthenticatedUser, Depends(require_permission("staff.manage"))]


@router.get("", response_model=StaffList)
def get_staff(_: CurrentTenant, user: Manager) -> StaffList:
    return service.list_staff(user)


@router.post("", status_code=201)
def post_staff(_: CurrentTenant, body: StaffIn, user: Manager, __: CsrfProtected) -> dict:
    return {"id": service.create_staff(user, body)}


@router.patch("/{staff_id}", status_code=204)
def patch_staff(
    _: CurrentTenant, staff_id: str, body: StaffPatch, user: Manager, __: CsrfProtected
) -> Response:
    service.update_staff(user, staff_id, body)
    return Response(status_code=204)


@router.post("/{staff_id}/password", status_code=204)
def post_password(
    _: CurrentTenant, staff_id: str, body: PasswordIn, user: Manager, __: CsrfProtected
) -> Response:
    service.reset_password(user, staff_id, body)
    return Response(status_code=204)
