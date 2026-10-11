"""FastAPI dependencies that enforce tenant-scoped access.

BAYAN BACKEND FIX PLAN — Phase 1 (F1 / H-001)
─────────────────────────────────────────────
``X-Tenant-ID`` must never select a tenant the caller isn't entitled to.

Semantics (1.1)
---------------
- Resolve ``request.state.tenant_id`` (the JWT ``tenant_id`` claim) if present.
- When ``X-Tenant-ID`` is present AND differs from the JWT tenant:
    - the caller is an admin (``check_admin_any``) → allow + audit-log the
      override;
    - otherwise → **reject 403**.
- When no JWT is present and the route is public → resolve the tenant from the
  header ONLY on routes explicitly opted in via
  ``require_tenant_access(allow_anonymous_header=True)``; otherwise fall back
  to the default tenant.

Middleware ordering fix (1.2)
-----------------------------
``TenantResolverMiddleware.dispatch`` runs before FastAPI resolves auth
dependencies, so it can never see the JWT ``tenant_id`` claim.  Tenant
*finalization* therefore lives here, in the ``get_current_tenant`` dependency
(Approach A): it merges the header with the JWT and re-activates the
authoritative tenant (and its derived schema) while running inside
``call_next``.
"""

from __future__ import annotations

import logging
import uuid
from collections.abc import Awaitable, Callable

from fastapi import Depends, HTTPException, Request, status

from application.ports.repositories.audit_repo import AuditRepo
from domain.entities.audit_event import AuditEvent
from presentation.api.auth import check_admin_any
from presentation.api.auth_deps import get_optional_user
from presentation.api.dependencies import get_container, resolve_dep
from shared.constants import DEFAULT_TENANT_ID
from shared.ids import TenantId, UserId, mk_tenant_id
from shared.tenant_context import TenantContext

logger = logging.getLogger("bayan.api.tenant_deps")

_SYSTEM_ACTOR = UserId("00000000000000000000000000000000")


def _parse_header_tenant(request: Request) -> TenantId | None:
    """Return the valid ``X-Tenant-ID`` header value, or ``None`` if absent."""
    raw = request.headers.get("X-Tenant-ID")
    if not raw:
        return None
    try:
        return mk_tenant_id(raw)
    except ValueError:
        # Malformed header on a tenant-scoped dependency → default-deny.
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail={"detail": "Invalid X-Tenant-ID header.", "code": "INVALID_INPUT"},
        ) from None


def _activate_tenant_scope(tenant_id: TenantId) -> None:
    """Set the tenant context and re-resolve the derived schema (F10)."""
    from infrastructure.database.engine import resolve_tenant_schema

    # TenantContext.set resets any previously-derived schema (F10).
    TenantContext.set(tenant_id)
    TenantContext.set_schema_name(resolve_tenant_schema(tenant_id))


async def _audit_tenant_override(
    request: Request,
    jwt_tenant: TenantId,
    target_tenant: TenantId,
) -> None:
    """Best-effort audit entry for an admin cross-tenant override (H-001).

    Mirrors the historical middleware behaviour (log + proceed) but records
    the override in the audit trail.  Never raises — the request must not
    fail because auditing is unavailable.
    """
    actor_id: UserId | None = getattr(request.state, "user_id", None)
    try:
        container = get_container(request)
    except HTTPException:
        return
    try:
        audit_repo = resolve_dep(container, AuditRepo, "AuditRepo")  # type: ignore[type-abstract]
    except HTTPException:
        return

    event = AuditEvent(
        tenant_id=target_tenant,
        id=uuid.uuid4().hex,
        actor_id=actor_id or _SYSTEM_ACTOR,
        action="tenant_scope.override",
        metadata={
            "jwt_tenant_id": str(jwt_tenant),
            "target_tenant_id": str(target_tenant),
            "method": request.method,
            "path": str(request.url.path),
        },
    )
    try:
        await audit_repo.log_event(event)
    except Exception:  # pragma: no cover — auditing must stay best-effort
        logger.warning("[TenantDeps] Failed to audit tenant override.", exc_info=True)


async def _enforce_tenant_access(
    request: Request,
    *,
    allow_anonymous_header: bool,
) -> TenantId:
    """Resolve + enforce the tenant for the current request (1.1 semantics)."""
    jwt_tenant: TenantId | None = getattr(request.state, "tenant_id", None)
    header_tenant = _parse_header_tenant(request)

    # No explicit header → JWT tenant wins, then the default tenant.
    if header_tenant is None:
        return jwt_tenant or DEFAULT_TENANT_ID

    # Header present, no JWT (public route) → opt-in only, else default tenant.
    if jwt_tenant is None:
        if allow_anonymous_header:
            return header_tenant
        logger.warning(
            "[TenantDeps] X-Tenant-ID=%r ignored on a non-opt-in public route; using the default tenant.",
            header_tenant,
        )
        return DEFAULT_TENANT_ID

    # Header present and matches the JWT tenant → unambiguous.
    if header_tenant == jwt_tenant:
        return header_tenant

    # Header differs from the JWT tenant → default-deny unless admin.
    if await check_admin_any(request):
        await _audit_tenant_override(request, jwt_tenant, header_tenant)
        logger.warning(
            "[TenantDeps] Admin override: JWT tenant %s -> X-Tenant-ID %s",
            jwt_tenant,
            header_tenant,
        )
        return header_tenant

    raise HTTPException(
        status_code=status.HTTP_403_FORBIDDEN,
        detail={
            "detail": "Cannot access another tenant's scope.",
            "code": "PERMISSION_DENIED",
        },
    )


async def get_current_tenant(
    request: Request,
    _: UserId | None = Depends(get_optional_user),
) -> TenantId:
    """JWT-aware tenant scope for routes that need tenancy (Approach A / 1.2).

    Depends on ``get_optional_user`` so a valid ``Authorization: Bearer``
    header populates ``request.state.tenant_id`` *before* the header/JWT merge
    happens — fixing the ordering bug where the middleware read state before
    auth dependencies set it.
    """
    tenant = await _enforce_tenant_access(request, allow_anonymous_header=False)
    _activate_tenant_scope(tenant)
    return tenant


def require_tenant_access(
    *,
    allow_anonymous_header: bool = False,
) -> Callable[[Request], Awaitable[TenantId]]:
    """Dependency factory for tenant-scoped routes.

    Usage::

        @router.get("/catalog/feed")
        async def feed(
            tenant: TenantId = Depends(require_tenant_access(allow_anonymous_header=True)),
        ): ...

    Parameters
    ----------
    allow_anonymous_header:
        When ``True`` and no JWT is present, honour ``X-Tenant-ID`` for this
        route (the public-route opt-in).  ``False`` (default) means a
        JWT-less caller always resolves to the default tenant.
    """

    async def _dependency(request: Request) -> TenantId:
        tenant = await _enforce_tenant_access(
            request,
            allow_anonymous_header=allow_anonymous_header,
        )
        _activate_tenant_scope(tenant)
        return tenant

    return _dependency


__all__ = ["get_current_tenant", "require_tenant_access"]
