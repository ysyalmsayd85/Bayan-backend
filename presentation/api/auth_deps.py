"""FastAPI dependencies for JWT-based authentication.

BAYAN AUTH MIGRATION — Phase 9, Batch 9.B
──────────────────────────────────────────
Provides ``get_current_user`` (JWT validation) and ``get_optional_user``
for endpoints that work with or without authentication.

SECURITY FIX: M-006
───────────────────
After successful JWT verification, the ``tenant_id`` claim is written to
``request.state.tenant_id`` so that ``TenantResolverMiddleware`` can read
it for per-request tenant context.
"""

from __future__ import annotations

import logging

from fastapi import Depends, Header, HTTPException, Request, status

from application.ports.external.jwt_port import JwtPort
from application.ports.repositories.session_repo import SessionRepo
from presentation.api.dependencies import get_jwt_port
from presentation.api.deps_auth import get_session_repo
from shared.errors import AppError, TokenExpiredError, TokenInvalidError
from shared.ids import SessionId, TenantId, UserId
from shared.result import Err, Ok
from shared.tenant_context import TenantContext

logger = logging.getLogger("bayan.api.auth_deps")


def _set_tenant_scope(tenant_id: TenantId) -> None:
    """Propagate the JWT *tenant_id* claim into the request context (M-006).

    F10: the tenant is set through ``TenantContext.set`` (which atomically
    resets any previously-derived schema) and the schema is immediately
    re-resolved, so the schema always follows the *final* tenant — never a
    tenant that was active earlier in the request.
    """
    TenantContext.set(tenant_id)
    from infrastructure.database.engine import resolve_tenant_schema

    TenantContext.set_schema_name(resolve_tenant_schema(tenant_id))


async def get_current_user(
    request: Request,
    authorization: str | None = Header(default=None, alias="Authorization"),
    jwt_port: JwtPort = Depends(get_jwt_port),
) -> UserId:
    """Dependency: validate the JWT and return the authenticated ``UserId``.

    Expects ``Authorization: Bearer <token>``.

    M-006: After verification, writes the JWT's ``tenant_id`` claim to
    ``request.state.tenant_id`` so that ``TenantResolverMiddleware`` can
    propagate it to ``TenantContext``.

    Raises
    ------
    401 — when the token is missing, expired, or invalid.
    """
    if not authorization:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail={"detail": "Missing Authorization header.", "code": "UNAUTHENTICATED"},
            headers={"WWW-Authenticate": "Bearer"},
        )

    scheme, _, token = authorization.partition(" ")
    if scheme.lower() != "bearer" or not token:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail={
                "detail": "Invalid Authorization header format. Expected 'Bearer <token>'.",
                "code": "UNAUTHENTICATED",
            },
            headers={"WWW-Authenticate": "Bearer"},
        )

    try:
        claims = await jwt_port.verify_access_token(token.strip())
    except TokenExpiredError:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail={"detail": "Access token has expired.", "code": "TOKEN_EXPIRED"},
            headers={"WWW-Authenticate": "Bearer"},
        ) from None
    except TokenInvalidError:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail={"detail": "Access token is invalid.", "code": "TOKEN_INVALID"},
            headers={"WWW-Authenticate": "Bearer"},
        ) from None

    # M-006: Propagate tenant_id from JWT to request.state and TenantContext.
    if claims.tenant_id is not None:
        request.state.tenant_id = TenantId(claims.tenant_id)
        _set_tenant_scope(TenantId(claims.tenant_id))

    # F-15: expose the authenticated user to middleware (idempotency cache
    # becomes per-user so logout can evict exactly that user's entries).
    request.state.user_id = claims.sub

    # R23: stash the verified claims so downstream guards
    # (``require_active_session``) can inspect the bound ``session_id`` without
    # re-verifying (and re-hitting the blacklist) a second time.
    request.state.jwt_claims = claims

    return UserId(claims.sub)


async def get_optional_user(
    request: Request,
    authorization: str | None = Header(default=None, alias="Authorization"),
    jwt_port: JwtPort = Depends(get_jwt_port),
) -> UserId | None:
    """Dependency: return ``UserId`` if a valid JWT is present, else ``None``.

    Never raises — missing or invalid tokens are silently ignored.

    M-006: When a valid token is found, the JWT's ``tenant_id`` claim is
    propagated to ``request.state.tenant_id``.
    """
    if not authorization:
        return None

    scheme, _, token = authorization.partition(" ")
    if scheme.lower() != "bearer" or not token:
        return None

    try:
        claims = await jwt_port.verify_access_token(token.strip())
        if claims.tenant_id is not None:
            request.state.tenant_id = TenantId(claims.tenant_id)
            _set_tenant_scope(TenantId(claims.tenant_id))
        request.state.user_id = claims.sub
        return UserId(claims.sub)
    except (TokenExpiredError, TokenInvalidError):
        return None


def _session_revoked() -> HTTPException:
    return HTTPException(
        status_code=status.HTTP_401_UNAUTHORIZED,
        detail={"detail": "Session has been revoked or expired.", "code": "SESSION_REVOKED"},
        headers={"WWW-Authenticate": "Bearer"},
    )


async def require_active_session(
    request: Request,
    current_user: UserId = Depends(get_current_user),
    session_repo: SessionRepo = Depends(get_session_repo),
) -> UserId:
    """Dependency: ensure the access token's session is still active.

    R23: unlike :func:`get_current_user` (which validates the JWT signature,
    expiry, and blacklist), this guard also rejects tokens whose bound
    ``session_id`` has been revoked or has expired in the session store. That
    makes the logout/revoke-all flow from §2.1 immediately effective for access
    tokens too, instead of waiting for their natural 15-minute expiry.

    Raises
    ------
    401 — session revoked, expired, or missing.
    503 — session store unavailable.
    """
    claims = getattr(request.state, "jwt_claims", None)
    session_id = getattr(claims, "session_id", None) if claims is not None else None

    # No session claim means ``get_current_user`` was overridden (tests) or the
    # token predates the session_id requirement; JWT validity is already enforced.
    if not session_id:
        return current_user

    result = await session_repo.get_by_id(SessionId(session_id))
    match result:
        case Ok(session):
            if not session.is_active:
                raise _session_revoked()
        case Err(err) if err is AppError.NOT_FOUND:
            raise _session_revoked()
        case Err(err):
            logger.error("[require_active_session] session store error: %s", err)
            raise HTTPException(
                status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
                detail={"detail": "Session store unavailable.", "code": "UNAVAILABLE"},
            )

    return current_user
