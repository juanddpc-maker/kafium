from __future__ import annotations

from typing import Annotated

from fastapi import APIRouter, Depends, Response

from app.core.errors import ProblemError
from app.core.tenant import CurrentTenant
from app.modules.identity.security import CsrfProtected, require_permission
from app.modules.identity.service import AuthenticatedUser
from app.modules.settings import maps_link, service
from app.modules.settings.schemas import (
    BranchAdminOut,
    BranchIn,
    BranchPatch,
    MapsLinkIn,
    MapsLinkOut,
    OnlineOrderingIn,
    SettingsIn,
    SettingsOut,
)

router = APIRouter(prefix="/api/v1/t/{slug}/settings", tags=["settings"])

Manager = Annotated[AuthenticatedUser, Depends(require_permission("settings.manage"))]


@router.get("", response_model=SettingsOut)
def get_settings(_: CurrentTenant, user: Manager) -> SettingsOut:
    return service.get_settings_for(user)


@router.put("", response_model=SettingsOut)
def put_settings(
    _: CurrentTenant, body: SettingsIn, user: Manager, __: CsrfProtected
) -> SettingsOut:
    return service.update_settings(user, body)


@router.put("/online-ordering", response_model=SettingsOut)
def put_online_ordering(
    _: CurrentTenant, body: OnlineOrderingIn, user: Manager, __: CsrfProtected
) -> SettingsOut:
    return service.set_online_ordering(user, body.enabled)


@router.get("/branches", response_model=list[BranchAdminOut])
def get_branches(_: CurrentTenant, user: Manager) -> list[BranchAdminOut]:
    return service.list_branches(user)


@router.post("/branches", status_code=201)
def post_branch(_: CurrentTenant, body: BranchIn, user: Manager, __: CsrfProtected) -> dict:
    return {"id": service.create_branch(user, body)}


@router.post("/branches/maps-link", response_model=MapsLinkOut)
def read_maps_link(
    _: CurrentTenant, body: MapsLinkIn, user: Manager, __: CsrfProtected
) -> MapsLinkOut:
    """The pin of a pasted Google Maps link (short links are followed to Google only)."""
    url = body.url.strip()
    try:
        found = maps_link.resolve(url)
    except ValueError as exc:
        raise ProblemError(422, "settings.maps_link_invalid", "Use a Google Maps link") from exc
    return MapsLinkOut(url=url, lat=found[0] if found else None, lng=found[1] if found else None)


@router.patch("/branches/{branch_id}", status_code=204)
def patch_branch(
    _: CurrentTenant, branch_id: str, body: BranchPatch, user: Manager, __: CsrfProtected
) -> Response:
    service.update_branch(user, branch_id, body)
    return Response(status_code=204)
