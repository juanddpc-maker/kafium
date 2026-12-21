"""Auth endpoints. Tenant: /api/v1/t/{slug}/auth/*; Kafium Control: /api/v1/control/auth/*."""

from __future__ import annotations

from fastapi import APIRouter, Request, Response

from app.core.tenant import CurrentTenant
from app.modules.identity import security, service
from app.modules.identity.schemas import LoginRequest, MeResponse
from app.modules.identity.security import (
    CONTROL_PREFIX,
    CsrfProtected,
    PlatformUser,
    TenantUser,
    TrustedOrigin,
)

tenant_router = APIRouter(prefix="/api/v1/t/{slug}/auth", tags=["auth"])
control_router = APIRouter(prefix=f"{CONTROL_PREFIX}/auth", tags=["auth (control)"])


# ------------------------------------------------------------------- tenant


@tenant_router.post("/login", response_model=MeResponse)
def tenant_login(
    body: LoginRequest,
    request: Request,
    response: Response,
    tenant: CurrentTenant,
    _: TrustedOrigin,
) -> MeResponse:
    issued = service.login_tenant_staff(
        tenant.id,
        body.username,
        body.password.get_secret_value(),
        ip=security.client_ip(request),
        user_agent=request.headers.get("user-agent"),
    )
    security.set_session_cookies(response, issued, security.tenant_prefix(tenant.slug))
    return MeResponse.of(issued.user)


@tenant_router.post("/refresh", response_model=MeResponse)
def tenant_refresh(
    request: Request, response: Response, tenant: CurrentTenant, _: CsrfProtected
) -> MeResponse:
    issued = service.refresh(tenant.id, request.cookies.get(security.REFRESH_COOKIE))
    security.set_session_cookies(response, issued, security.tenant_prefix(tenant.slug))
    return MeResponse.of(issued.user)


@tenant_router.post("/logout", status_code=204)
def tenant_logout(
    response: Response, tenant: CurrentTenant, user: TenantUser, _: CsrfProtected
) -> Response:
    service.logout(user)
    response.status_code = 204
    security.clear_session_cookies(response, security.tenant_prefix(tenant.slug))
    return response


@tenant_router.get("/me", response_model=MeResponse)
def tenant_me(user: TenantUser, response: Response) -> MeResponse:
    response.headers["Cache-Control"] = "no-store"
    return MeResponse.of(user)


# ------------------------------------------------------------------ control


@control_router.post("/login", response_model=MeResponse)
def control_login(
    body: LoginRequest, request: Request, response: Response, _: TrustedOrigin
) -> MeResponse:
    issued = service.login_platform(
        body.username,
        body.password.get_secret_value(),
        ip=security.client_ip(request),
        user_agent=request.headers.get("user-agent"),
    )
    security.set_session_cookies(response, issued, CONTROL_PREFIX)
    return MeResponse.of(issued.user)


@control_router.post("/refresh", response_model=MeResponse)
def control_refresh(request: Request, response: Response, _: CsrfProtected) -> MeResponse:
    issued = service.refresh(None, request.cookies.get(security.REFRESH_COOKIE))
    security.set_session_cookies(response, issued, CONTROL_PREFIX)
    return MeResponse.of(issued.user)


@control_router.post("/logout", status_code=204)
def control_logout(response: Response, user: PlatformUser, _: CsrfProtected) -> Response:
    service.logout(user)
    response.status_code = 204
    security.clear_session_cookies(response, CONTROL_PREFIX)
    return response


@control_router.get("/me", response_model=MeResponse)
def control_me(user: PlatformUser, response: Response) -> MeResponse:
    response.headers["Cache-Control"] = "no-store"
    return MeResponse.of(user)
