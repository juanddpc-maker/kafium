from __future__ import annotations

from typing import Annotated

from fastapi import APIRouter, Depends, Response

from app.core.tenant import CurrentTenant
from app.modules.catalog import modifiers, service, variants
from app.modules.catalog.schemas import (
    CatalogOut,
    CategoryIn,
    CategoryPatch,
    GroupProductsIn,
    MenuOut,
    ModifierGroupIn,
    ModifierGroupPatch,
    ModifierOptionIn,
    ModifierOptionPatch,
    ProductGroupsIn,
    ProductIn,
    ProductPatch,
    ProductVariantsIn,
)
from app.modules.identity.security import CsrfProtected, require_permission
from app.modules.identity.service import AuthenticatedUser

router = APIRouter(prefix="/api/v1/t/{slug}/catalog", tags=["catalog"])
public_router = APIRouter(prefix="/api/v1/t/{slug}/public", tags=["catalog"])

Reader = Annotated[AuthenticatedUser, Depends(require_permission("catalog.read"))]
Writer = Annotated[AuthenticatedUser, Depends(require_permission("catalog.write"))]


@router.get("", response_model=CatalogOut)
def get_catalog(_: CurrentTenant, user: Reader) -> CatalogOut:
    return service.get_catalog(user)


@router.post("/categories", status_code=201)
def create_category(_: CurrentTenant, body: CategoryIn, user: Writer, __: CsrfProtected) -> dict:
    return {"id": service.create_category(user, body)}


@router.patch("/categories/{category_id}", status_code=204)
def update_category(
    _: CurrentTenant, category_id: str, body: CategoryPatch, user: Writer, __: CsrfProtected
) -> Response:
    service.update_category(user, category_id, body)
    return Response(status_code=204)


@router.post("/categories/{category_id}/archive", status_code=204)
def archive_category(
    _: CurrentTenant, category_id: str, user: Writer, __: CsrfProtected
) -> Response:
    service.archive_category(user, category_id)
    return Response(status_code=204)


@router.post("/products", status_code=201)
def create_product(_: CurrentTenant, body: ProductIn, user: Writer, __: CsrfProtected) -> dict:
    return {"id": service.create_product(user, body)}


@router.patch("/products/{product_id}", status_code=204)
def update_product(
    _: CurrentTenant, product_id: str, body: ProductPatch, user: Writer, __: CsrfProtected
) -> Response:
    service.update_product(user, product_id, body)
    return Response(status_code=204)


@router.post("/products/{product_id}/archive", status_code=204)
def archive_product(_: CurrentTenant, product_id: str, user: Writer, __: CsrfProtected) -> Response:
    service.archive_product(user, product_id)
    return Response(status_code=204)


@router.post("/modifier-groups", status_code=201)
def create_group(_: CurrentTenant, body: ModifierGroupIn, user: Writer, __: CsrfProtected) -> dict:
    return {"id": modifiers.create_group(user, body)}


@router.patch("/modifier-groups/{group_id}", status_code=204)
def update_group(
    _: CurrentTenant, group_id: str, body: ModifierGroupPatch, user: Writer, __: CsrfProtected
) -> Response:
    modifiers.update_group(user, group_id, body)
    return Response(status_code=204)


@router.post("/modifier-groups/{group_id}/archive", status_code=204)
def archive_group(_: CurrentTenant, group_id: str, user: Writer, __: CsrfProtected) -> Response:
    modifiers.archive_group(user, group_id)
    return Response(status_code=204)


@router.post("/modifier-groups/{group_id}/options", status_code=201)
def create_option(
    _: CurrentTenant, group_id: str, body: ModifierOptionIn, user: Writer, __: CsrfProtected
) -> dict:
    return {"id": modifiers.create_option(user, group_id, body)}


@router.patch("/modifier-options/{option_id}", status_code=204)
def update_option(
    _: CurrentTenant, option_id: str, body: ModifierOptionPatch, user: Writer, __: CsrfProtected
) -> Response:
    modifiers.update_option(user, option_id, body)
    return Response(status_code=204)


@router.post("/modifier-options/{option_id}/archive", status_code=204)
def archive_option(_: CurrentTenant, option_id: str, user: Writer, __: CsrfProtected) -> Response:
    modifiers.archive_option(user, option_id)
    return Response(status_code=204)


@router.put("/products/{product_id}/modifier-groups", status_code=204)
def set_product_groups(
    _: CurrentTenant, product_id: str, body: ProductGroupsIn, user: Writer, __: CsrfProtected
) -> Response:
    modifiers.set_product_groups(user, product_id, body)
    return Response(status_code=204)


@public_router.get("/menu", response_model=MenuOut)
def public_menu(tenant: CurrentTenant) -> MenuOut:
    """Public menu: active categories and products of one cafeteria."""
    return service.public_menu(tenant.id)


@router.put("/products/{product_id}/variants", status_code=204)
def set_product_variants(
    _: CurrentTenant, product_id: str, body: ProductVariantsIn, user: Writer, __: CsrfProtected
) -> Response:
    variants.set_product_variants(user, product_id, body)
    return Response(status_code=204)


@router.put("/modifier-groups/{group_id}/products", status_code=204)
def set_group_products(
    _: CurrentTenant, group_id: str, body: GroupProductsIn, user: Writer, __: CsrfProtected
) -> Response:
    modifiers.set_group_products(user, group_id, body)
    return Response(status_code=204)
