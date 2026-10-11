"""FastAPI middleware that resolves the current tenant from the request context.

SAAS TRANSFORMATION — Phase 1, S2
──────────────────────────────────

Reads the tenant ID from:
1. ``X-Tenant-ID`` header (direct tenant override)
2. ``tenant_id`` claim in the JWT Bearer token (extracted by auth dependencies)

SECURITY FIX H-001 / F1 — Phase 1
─────────────────────────────────
Tenant *finalization* now lives in the enforcement dependencies
(``presentation.api.tenant_deps``): ``get_current_tenant`` merges the
``X-Tenant-ID`` header with the JWT ``tenant_id`` claim and default-denies a
mismatch unless the caller is an admin.  This middleware only provides a
provisional tenant + schema for code that runs before dependency resolution
(``dispatch`` always runs before FastAPI sets ``request.state.tenant_id`` from
the JWT, so the JWT claim is never readable here).
"""

from __future__ import annotations

import logging

from starlette.middleware.base import BaseHTTPMiddleware, RequestResponseEndpoint
from starlette.requests import Request
from starlette.responses import Response

from shared.constants import DEFAULT_TENANT_ID
from shared.ids import TenantId, mk_tenant_id
from shared.tenant_context import TenantContext

logger = logging.getLogger(__name__)


class TenantResolverMiddleware(BaseHTTPMiddleware):
    """Middleware that resolves and sets a provisional tenant context.

    This runs before auth dependencies, so it can only see the
    ``X-Tenant-ID`` header.  The authoritative tenant for tenant-scoped routes
    is re-activated by ``get_current_tenant`` / ``require_tenant_access``
    inside ``call_next`` (1.2, Approach A).

    Falls back to the default tenant (all-zeros UUID).  After the response is
    generated, the tenant context is reset.
    """

    async def dispatch(
        self,
        request: Request,
        call_next: RequestResponseEndpoint,
    ) -> Response:
        tenant_id = self._resolve_tenant(request)
        TenantContext.set(tenant_id)
        # P1-4: resolve + set the Postgres schema scope for this tenant from the
        # config-driven allowlist.  The default tenant maps to the configured
        # default schema (public / logical tenancy); any explicitly-scoped
        # schema that is NOT in the allowlist is denied fail-closed at the DB
        # layer (assert_active_schema_allowed in engine.py).
        from infrastructure.database.engine import resolve_tenant_schema

        TenantContext.set_schema_name(resolve_tenant_schema(tenant_id))
        try:
            response = await call_next(request)
            return response
        finally:
            TenantContext.reset()

    def _resolve_tenant(self, request: Request) -> TenantId:
        """Return the provisional tenant: ``X-Tenant-ID`` header or default.

        The JWT ``tenant_id`` claim is NOT considered here — it is written to
        ``request.state.tenant_id`` by auth dependencies *after* ``dispatch``
        starts.  The enforcement dependency merges header + JWT authoritatively.
        """
        header_tenant = request.headers.get("X-Tenant-ID")
        if header_tenant:
            try:
                return mk_tenant_id(header_tenant)
            except ValueError:
                logger.warning(
                    "[TenantResolver] Invalid X-Tenant-ID header: %r, falling back to default tenant.",
                    header_tenant,
                )

        return DEFAULT_TENANT_ID
