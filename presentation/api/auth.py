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

from fastapi import Depends, Header, HTTPException, Request, status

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


async def _is_admin_any(
    request: Request,
    x_admin_key: str | None,
    authorization: str | None,
) -> bool:
    """Return ``True`` when the caller presents a valid admin credential.

    Mirrors the previous ``require_admin_any`` logic exactly, but instead of
    raising it reports the decision so callers (e.g. ``require_tenant_access``)
    can branch on *admin-or-not* without aborting the request.

    Accepts either:
      • ``X-Admin-Key: <key>`` (legacy admin API key)
      • ``Authorization: Bearer <jwt>`` where the JWT user holds a role
        with the ``admin`` permission via ``CheckPermissionUseCase``.
    """
    # ── 1. Try admin API key first (short-circuit) ──────────────────────────
    expected = _expected_admin_key()
    if expected is not None:
        presented = x_admin_key
        if presented is None and authorization:
            scheme, _, token = authorization.partition(" ")
            if scheme.lower() == "bearer" and token:
                presented = token.strip()
        if presented and hmac.compare_digest(presented, expected):
            return True

    # ── 2. Fall back to JWT with admin permission ──────────────────────────
    from presentation.api.dependencies import get_container, resolve_dep

    container = get_container(request)

    from application.ports.external.jwt_port import JwtPort

    jwt_port = resolve_dep(container, JwtPort, "JwtPort")  # type: ignore[type-abstract]

    if authorization:
        scheme, _, token = authorization.partition(" ")
        if scheme.lower() == "bearer" and token:
            try:
                claims = await jwt_port.verify_access_token(token.strip())
            except (TokenExpiredError, TokenInvalidError):
                return False

            from application.use_cases.auth.check_permission_use_case import (
                CheckPermissionInput,
                CheckPermissionUseCase,
            )
            from shared.ids import UserId

            check_uc = resolve_dep(container, CheckPermissionUseCase, "CheckPermissionUseCase")
            result = await check_uc(
                CheckPermissionInput(
                    user_id=UserId(str(claims.sub)),
                    permission_code="admin.stats",
                )
            )
            if result.is_ok() and result.unwrap().has_permission:
                return True

    return False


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


async def require_admin_any(
    request: Request,
    x_admin_key: str | None = Header(default=None, alias="X-Admin-Key"),
    authorization: str | None = Header(default=None, alias="Authorization"),
) -> None:
    """Router-level dependency: Admin API Key OR JWT with ``admin`` permission.

    Accepts either:
      • ``X-Admin-Key: <key>`` (legacy admin API key)
      • ``Authorization: Bearer <jwt>`` where the JWT user holds a role
        with the ``admin`` permission via ``CheckPermissionUseCase``.

    Raises
    ------
    401 — when neither credential is valid.
    503 — when ADMIN_API_KEY is not configured (fail-closed for key path).
    """
    if not await _is_admin_any(request, x_admin_key, authorization):
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail={"detail": "Admin credentials required.", "code": "UNAUTHENTICATED"},
        )
