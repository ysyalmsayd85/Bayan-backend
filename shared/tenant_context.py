"""Per-request/operation tenant context holder.

SAAS TRANSFORMATION — Phase 1, S2
──────────────────────────────────

Uses ``contextvars.ContextVar`` so that the current tenant ID is
automatically scoped to the current async task/request — no global
mutable state, no thread-safety issues.

Usage::

    from shared.tenant_context import TenantContext

    # Set at the start of a request
    TenantContext.set(tenant_id)

    # Read anywhere in the call stack
    current = TenantContext.get()

    # Reset when the request is done
    TenantContext.reset()
"""

from __future__ import annotations

from contextvars import ContextVar

from shared.ids import TenantId

__all__ = ["TenantContext"]


class TenantContext:
    """Holds the current tenant_id for the request/operation scope.

    The context is per-async-task — concurrent requests do not interfere.
    """

    _context: ContextVar[TenantId | None] = ContextVar("tenant_id", default=None)
    _schema: ContextVar[str | None] = ContextVar("tenant_schema", default=None)

    @classmethod
    def get(cls) -> TenantId | None:
        """Return the current tenant ID, or ``None`` if not set."""
        return cls._context.get()

    @classmethod
    def set(cls, tenant_id: TenantId) -> None:
        """Set the tenant ID for the current scope.

        F10 (tenant/schema divergence): changing the tenant also resets the
        derived Postgres schema, so a stale schema scoped to a *previous*
        tenant can never leak into the new tenant's scope.  Callers that need
        a schema must re-resolve it after ``set`` via ``resolve_tenant_schema``
        and ``set_schema_name`` (as the tenant resolver and
        ``get_current_tenant`` do).
        """
        cls._context.set(tenant_id)
        cls._schema.set(None)

    @classmethod
    def reset(cls) -> None:
        """Reset the tenant ID and schema to ``None`` for the current scope."""
        cls._context.set(None)
        cls._schema.set(None)

    @classmethod
    def require(cls) -> TenantId:
        """Return the current tenant ID, or raise ``RuntimeError``.

        Use this in repository adapters where a tenant is always expected.
        """
        tenant_id = cls._context.get()
        if tenant_id is None:
            raise RuntimeError("TenantContext not set — no tenant_id for current scope")
        return tenant_id

    @classmethod
    def get_schema_name(cls) -> str | None:
        """Return the current Postgres schema name, or ``None``."""
        return cls._schema.get()

    @classmethod
    def set_schema_name(cls, schema_name: str | None) -> None:
        """Set the Postgres schema name for the current scope."""
        cls._schema.set(schema_name)
