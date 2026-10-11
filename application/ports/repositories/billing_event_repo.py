"""Billing event repo port — idempotency ledger for PSP webhooks (P1-2)."""

from __future__ import annotations

from typing import Protocol, runtime_checkable

from domain.entities.billing_event import BillingEvent
from shared.errors import AppError
from shared.ids import TenantId
from shared.result import Result


@runtime_checkable
class BillingEventRepo(Protocol):
    async def record(self, event: BillingEvent) -> Result[bool, AppError]:
        """Persist a processed webhook event.

        Returns ``Ok(True)`` if inserted fresh, ``Ok(False)`` if it was a
        duplicate (already recorded) — the caller must treat duplicates as
        "already fulfilled".
        """
        ...

    async def exists(self, provider: str, provider_event_id: str) -> Result[bool, AppError]:
        """Return whether an event with this (provider, event_id) was recorded."""
        ...

    async def list_for_tenant(
        self,
        tenant_id: TenantId,
        limit: int = 50,
        offset: int = 0,
    ) -> Result[list[BillingEvent], AppError]:
        """List billing events for a tenant, newest first (Stage 2.7)."""
        ...

    async def count_for_tenant(self, tenant_id: TenantId) -> Result[int, AppError]:
        """Count billing events for a tenant (Stage 2.7 pagination)."""
        ...
