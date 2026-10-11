"""Use Case: Get billing history for the current tenant (Stage 2.7).

GET /billing/history — paginated billing_events for the caller's tenant,
ordered by created_at DESC.  The tenant comes from the JWT (never the
X-Tenant-ID header) via ``require_billing_tenant``.
"""

from __future__ import annotations

from dataclasses import dataclass, field

from application.ports.repositories.billing_event_repo import BillingEventRepo
from shared.errors import AppError
from shared.ids import TenantId
from shared.result import Err, Ok, Result


@dataclass(frozen=True, slots=True, kw_only=True)
class GetBillingHistoryInput:
    tenant_id: TenantId
    page: int = 1
    page_size: int = 50


@dataclass(frozen=True, slots=True, kw_only=True)
class BillingHistoryEntry:
    id: str
    provider: str
    provider_event_id: str
    event_type: str
    tier: str
    amount_cents: int = 0
    currency: str = "usd"
    status: str = "processed"
    created_at: str = ""


@dataclass(frozen=True, slots=True, kw_only=True)
class GetBillingHistoryOutput:
    events: list[BillingHistoryEntry] = field(default_factory=list)
    total: int = 0


class GetBillingHistoryUseCase:
    """Return recent billing events for a tenant, newest first."""

    def __init__(self, event_repo: BillingEventRepo) -> None:
        self._event_repo = event_repo

    async def __call__(
        self,
        input_dto: GetBillingHistoryInput,
    ) -> Result[GetBillingHistoryOutput, AppError]:
        page_size = min(max(input_dto.page_size, 1), 100)
        offset = max(input_dto.page - 1, 0) * page_size

        events_result = await self._event_repo.list_for_tenant(
            input_dto.tenant_id,
            limit=page_size,
            offset=offset,
        )
        if events_result.is_err():
            return Err(events_result.unwrap_err())

        count_result = await self._event_repo.count_for_tenant(input_dto.tenant_id)
        if count_result.is_err():
            return Err(count_result.unwrap_err())

        events = [
            BillingHistoryEntry(
                id=e.id,
                provider=e.provider,
                provider_event_id=e.provider_event_id,
                event_type=e.event_type,
                tier=e.tier,
                amount_cents=e.amount_cents,
                currency=e.currency,
                status=e.status,
                created_at=e.created_at.isoformat() if e.created_at else "",
            )
            for e in events_result.unwrap()
        ]
        return Ok(GetBillingHistoryOutput(events=events, total=count_result.unwrap()))
