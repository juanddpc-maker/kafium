"""Cookies, CSRF double-submit, Origin check and the auth dependencies.

Cookies (docs/AUTHENTICATION.md §5.5) are host-only and path-scoped, so a
Casa Café session is never sent to Café Origen even on one local host:

* ``kf_at``   access JWT, HttpOnly, Path=/api/v1/t/{slug} (or /api/v1/control)
* ``kf_rt``   refresh token, HttpOnly, SameSite=Strict, Path=<prefix>/auth/refresh
* ``kf_csrf`` random value readable by JS, echoed in ``X-CSRF-Token``
"""

from __future__ import annotations

import hmac
import ipaddress
from collections.abc import Callable
from typing import Annotated
from urllib.parse import urlsplit

from fastapi import Depends, Request, Response

from app.core.config import get_settings
from app.core.errors import ProblemError
from app.core.tenant import CurrentTenant
from app.modules.identity import service, tokens
from app.modules.identity.service import AuthenticatedUser, IssuedSession

ACCESS_COOKIE = "kf_at"
REFRESH_COOKIE = "kf_rt"
CSRF_COOKIE = "kf_csrf"
CSRF_HEADER = "X-CSRF-Token"
CONTROL_PREFIX = "/api/v1/control"


def tenant_prefix(slug: str) -> str:
    return f"/api/v1/t/{slug}"


def client_ip(request: Request) -> str | None:
    """The direct peer address, or None when it isn't an IP (test clients)."""
    host = request.client.host if request.client else None
    try:
        return str(ipaddress.ip_address(host)) if host else None
    except ValueError:
        return None


def set_session_cookies(response: Response, issued: IssuedSession, prefix: str) -> None:
    secure = get_settings().secure_cookies
    response.set_cookie(
        ACCESS_COOKIE,
        issued.access_token,
        max_age=issued.access_max_age,
        path=prefix,
        httponly=True,
        secure=secure,
        samesite="lax",
    )
    response.set_cookie(
        REFRESH_COOKIE,
        issued.refresh_token,
        max_age=issued.refresh_max_age,
        path=f"{prefix}/auth/refresh",
        httponly=True,
        secure=secure,
        samesite="strict",
    )
    response.set_cookie(
        CSRF_COOKIE,
        tokens.new_opaque_token(),
        max_age=issued.refresh_max_age,
        path="/",
        httponly=False,
        secure=secure,
        samesite="lax",
    )
    response.headers["Cache-Control"] = "no-store"


def clear_session_cookies(response: Response, prefix: str) -> None:
    secure = get_settings().secure_cookies
    response.delete_cookie(ACCESS_COOKIE, path=prefix, httponly=True, secure=secure)
    response.delete_cookie(
        REFRESH_COOKIE, path=f"{prefix}/auth/refresh", httponly=True, secure=secure
    )
    response.headers["Cache-Control"] = "no-store"


def _origin_of(value: str | None) -> str | None:
    if not value:
        return None
    parts = urlsplit(value)
    if not parts.scheme or not parts.netloc:
        return None
    return f"{parts.scheme}://{parts.netloc}".lower()


def require_trusted_origin(request: Request) -> None:
    """State-changing auth requests must come from a Kafium web origin."""
    origin = _origin_of(request.headers.get("origin")) or _origin_of(request.headers.get("referer"))
    trusted = {o.lower() for o in get_settings().trusted_origins}
    if origin is None or origin not in trusted:
        raise ProblemError(403, "auth.origin_rejected", "Request origin is not allowed")


def require_csrf(request: Request) -> None:
    require_trusted_origin(request)
    cookie = request.cookies.get(CSRF_COOKIE, "")
    header = request.headers.get(CSRF_HEADER, "")
    if not cookie or not header or not hmac.compare_digest(cookie, header):
        raise ProblemError(403, "auth.csrf_failed", "Missing or invalid CSRF token")


TrustedOrigin = Annotated[None, Depends(require_trusted_origin)]
CsrfProtected = Annotated[None, Depends(require_csrf)]


def current_tenant_user(request: Request, tenant: CurrentTenant) -> AuthenticatedUser:
    return service.authenticate_tenant(tenant.id, request.cookies.get(ACCESS_COOKIE))


def current_platform_user(request: Request) -> AuthenticatedUser:
    return service.authenticate_platform(request.cookies.get(ACCESS_COOKIE))


TenantUser = Annotated[AuthenticatedUser, Depends(current_tenant_user)]
PlatformUser = Annotated[AuthenticatedUser, Depends(current_platform_user)]


def _forbidden() -> ProblemError:
    return ProblemError(403, "auth.forbidden", "You don't have permission to do this")


def require_permission(code: str) -> Callable[..., AuthenticatedUser]:
    """Tenant-scope permission check, enforced in the API (hiding UI is not authz)."""

    def dependency(user: TenantUser) -> AuthenticatedUser:
        if not user.has(code):
            raise _forbidden()
        return user

    return dependency


def require_platform_permission(code: str) -> Callable[..., AuthenticatedUser]:
    def dependency(user: PlatformUser) -> AuthenticatedUser:
        if not user.has(code):
            raise _forbidden()
        return user

    return dependency
