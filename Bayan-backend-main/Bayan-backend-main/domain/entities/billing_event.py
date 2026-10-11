from __future__ import annotations

from dataclasses import dataclass, field

from shared.ids import TenantId
from shared.time_utils import UtcDatetime, utc_now


@dataclass(frozen=True)
class BillingEvent:
    id: str
    tenant_id: TenantId
    provider: str
    provider_event_id: str
    event_type: str
    tier: str = "FREE"
    amount_cents: int = 0
    currency: str = "usd"
    status: str = "processed"
    raw: dict = field(default_factory=dict)
    created_at: UtcDatetime = utc_now()
