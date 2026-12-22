"""presentation/api/auth.py.

──────────────────────────────────────────────────────────────────────────────
API authentication / authorization dependencies for the Bayan API.

BAYAN AUTH MIGRATION — Phase 11
───────────────────────────────
The legacy ``X-User-Id`` header-based ``get_current_user`` has been replaced
by the JWT Bearer-token version in ``auth_deps.py``.  This module now re-exports
that implementation so existing routers (``admin_router``, ``requests_router``)
continue to work without import changes.

Admin auth (``require_admin``) remains here — it uses a separate
``ADMIN_API_KEY`` header and is not part of the JWT flow.

FAIL-CLOSED
───────────
If ``ADMIN_API_KEY`` is not configured, every protected request is REJECTED
(503) rather than silently left open — a missing secret must never mean "no
auth required".
"""

from __future__ import annotations

import hmac
import logging
import os
from collections.abc import Awaitable, Callable
from typing import TYPE_CHECKING

from fastapi import Depends, Header, HTTPException, Request, status

if TYPE_CHECKING:
    from fastapi import FastAPI

from config.settings import get_settings
from presentation.api.auth_deps import get_current_user as _get_current_user_jwt
from shared.errors import TokenExpiredError, TokenInvalidError
from shared.ids import UserId

logger = logging.getLogger("bayan.api.auth")

_ADMIN_KEY_ENV = "ADMIN_API_KEY"


def _expected_admin_key() -> str | None:
    # L-001: Read from env var first (allows runtime/dynamic config for tests
    # and containerised deployments), fall back to Pydantic settings for
    # boot-time validation and documentation.
    key = os.environ.get(_ADMIN_KEY_ENV)
    if key:
        return key.strip()
    try:
        return get_settings().ADMIN_API_KEY
    except Exception:
        return None


async def require_admin(
    x_admin_key: str | None = Header(default=None, alias="X-Admin-Key"),
    authorization: str | None = Header(default=None, alias="Authorization"),
) -> None:
    """Router/endpoint dependency: allow only callers presenting the admin key.

    Accepts the key via either header:
      • ``X-Admin-Key: <key>``
      • ``Authorization: Bearer <key>``

    Raises
    ------
    ──────
    503 — when ``ADMIN_API_KEY`` is not configured (fail-closed).
    401 — when the key is missing or does not match (constant-time compare).

    """
    expected = _expected_admin_key()
    if expected is None:
        logger.warning(
            "[auth] %s is not set — rejecting request (fail-closed).",
            _ADMIN_KEY_ENV,
        )
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail={"detail": "Admin API key is not configured.", "code": "UNAVAILABLE"},
        )

    presented = x_admin_key
    if presented is None and authorization:
        scheme, _, token = authorization.partition(" ")
        if scheme.lower() == "bearer" and token:
            presented = token.strip()

    if not presented or not hmac.compare_digest(presented, expected):
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail={"detail": "Invalid or missing admin credentials.", "code": "UNAUTHENTICATED"},
            headers={"WWW-Authenticate": "Bearer"},
        )


async def get_current_user(
    current_user: UserId = Depends(_get_current_user_jwt),
) -> UserId:
    """Dependency: return the authenticated user's ``UserId``.

    BAYAN AUTH MIGRATION — Phase 11
    ────────────────────────────────
    Canonical implementation lives in ``auth_deps.get_current_user``.
    This wrapper exists solely for backward compatibility — routers that
    import ``get_current_user`` from ``auth.py`` continue to work.
    New code should import directly from ``presentation.api.auth_deps``.
    """
    return current_user


def _presented_admin_key(x_admin_key: str | None, authorization: str | None) -> str | None:
    presented = x_admin_key
    if presented is None and authorization:
        scheme, _, token = authorization.partition(" ")
        if scheme.lower() == "bearer" and token:
            presented = token.strip()
    return presented


def _has_valid_admin_api_key(x_admin_key: str | None, authorization: str | None) -> bool:
    expected = _expected_admin_key()
    if expected is None:
        return False
    presented = _presented_admin_key(x_admin_key, authorization)
    return bool(presented and hmac.compare_digest(presented, expected))


async def _jwt_has_any_permission(
    request: Request, authorization: str | None, permission_codes: tuple[str, ...]
) -> bool:
    if not authorization:
        return False
    scheme, _, token = authorization.partition(" ")
    if scheme.lower() != "bearer" or not token:
        return False

    from application.ports.external.jwt_port import JwtPort
    from application.use_cases.auth.check_permission_use_case import (
        CheckPermissionInput,
        CheckPermissionUseCase,
    )
    from presentation.api.dependencies import get_container, resolve_dep
    from shared.ids import UserId

    container = get_container(request)
    jwt_port = resolve_dep(container, JwtPort, "JwtPort")  # type: ignore[type-abstract]
    try:
        claims = await jwt_port.verify_access_token(token.strip())
    except (TokenExpiredError, TokenInvalidError):
        return False

    check_uc = resolve_dep(container, CheckPermissionUseCase, "CheckPermissionUseCase")
    user_id = UserId(str(claims.sub))
    for code in permission_codes:
        result = await check_uc(CheckPermissionInput(user_id=user_id, permission_code=code))
        if result.is_ok() and result.unwrap().has_permission:
            return True
    return False


async def _is_admin_any(
    request: Request,
    x_admin_key: str | None,
    authorization: str | None,
) -> bool:
    """Return ``True`` when caller has legacy admin key or admin.stats permission.

    Kept for backward-compatible call sites (e.g. tenant override checks).
    """
    if _has_valid_admin_api_key(x_admin_key, authorization):
        return True
    return await _jwt_has_any_permission(request, authorization, ("admin.stats",))


async def check_admin_any(request: Request) -> bool:
    """Dependency-free admin check reading credentials from ``request.headers``.

    Used by ``require_tenant_access`` / ``get_current_tenant`` to decide
    whether a JWT/header tenant mismatch is a legitimate admin override.
    """
    return await _is_admin_any(
        request,
        x_admin_key=request.headers.get("X-Admin-Key"),
        authorization=request.headers.get("Authorization"),
    )


def require_admin_permission(*permission_codes: str) -> Callable[..., Awaitable[None]]:
    """Require admin API key OR a JWT holding any of the given permissions."""
    required = tuple(permission_codes)

    async def _dep(
        request: Request,
        x_admin_key: str | None = Header(default=None, alias="X-Admin-Key"),
        authorization: str | None = Header(default=None, alias="Authorization"),
    ) -> None:
        if _has_valid_admin_api_key(x_admin_key, authorization):
            return
        if required and await _jwt_has_any_permission(request, authorization, required):
            return
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail={"detail": "Admin credentials required.", "code": "UNAUTHENTICATED"},
        )

    _dep.permission_codes = required
    _dep.is_admin_permission_dep = True
    return _dep


def override_admin_permissions(app: FastAPI, override: Callable[..., Awaitable[None]]) -> None:
    """Register ``override`` for every ``require_admin_permission`` dependency on ``app``.

    Test-only convenience: existing admin route tests bypass ``require_admin_any``
    and must also bypass the endpoint-specific permission dependencies.
    """
    seen: set[int] = set()

    def _register(candidates: object) -> None:
        for dependency in candidates or []:
            call = getattr(dependency, "dependency", None) or getattr(dependency, "call", None)
            if getattr(call, "is_admin_permission_dep", False):
                app.dependency_overrides[call] = override
            _register(getattr(dependency, "dependencies", None))

    def _walk(routes: object) -> None:
        for route in routes or []:
            if id(route) in seen:
                continue
            seen.add(id(route))
            _register(getattr(route, "dependencies", None))
            _register(getattr(getattr(route, "dependant", None), "dependencies", None))
            _walk(getattr(route, "original_router", None) and getattr(route.original_router, "routes", None))
            _walk(getattr(route, "routes", None))

    _walk(app.routes)


async def require_admin_any(
    request: Request,
    x_admin_key: str | None = Header(default=None, alias="X-Admin-Key"),
    authorization: str | None = Header(default=None, alias="Authorization"),
) -> None:
    """Backward-compat broad admin gate.

    Prefer ``require_admin_permission(...)`` for endpoint-specific least privilege.
    """
    if not await _is_admin_any(request, x_admin_key, authorization):
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail={"detail": "Admin credentials required.", "code": "UNAUTHENTICATED"},
        )
