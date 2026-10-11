"""Outbound Port — Tenant Aggregate Repository.

application/ports/repositories/tenant_repo.py
──────────────────────────────────────────────────────────────────────────────

Defines the *pure interface* that any Tenant persistence adapter must
satisfy.  No infrastructure concerns leak into this module.
"""

from __future__ import annotations

from typing import Protocol, runtime_checkable

from domain.entities.tenant import Tenant
from shared.errors import AppError
from shared.ids import TenantId
from shared.result import Result

__all__ = ["TenantRepo"]


@runtime_checkable
class TenantRepo(Protocol):
    """Outbound port for ``Tenant`` aggregate persistence."""

    async def get_by_id(
        self,
        tenant_id: TenantId,
    ) -> Result[Tenant, AppError]:
        """Retrieve the ``Tenant`` identified by *tenant_id*.

        Returns ``Err(AppError.NOT_FOUND)`` if no tenant exists.
        """
        ...

    async def get_by_slug(
        self,
        slug: str,
    ) -> Result[Tenant, AppError]:
        """Retrieve a ``Tenant`` by its unique URL-safe slug."""
        ...

    async def save(
        self,
        tenant: Tenant,
    ) -> Result[None, AppError]:
        """Persist *tenant*, inserting or updating as needed."""
        ...

    async def delete(
        self,
        tenant_id: TenantId,
    ) -> Result[None, AppError]:
        """Hard-delete a tenant row by *tenant_id*."""
        ...

    async def list_all(
        self,
    ) -> Result[list[Tenant], AppError]:
        """Return all tenants in the system."""
        ...
