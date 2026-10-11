"""LoginEvent — an audit record of a login attempt.

BAYAN AUTH MIGRATION — Phase 3
───────────────────────────────
"""

from __future__ import annotations

from dataclasses import dataclass, field

from shared.ids import LoginEventId, TenantId, UserId
from shared.time_utils import UtcDatetime, utc_now


@dataclass(frozen=True, slots=True, kw_only=True)
class LoginEvent:
    """A single authentication attempt."""

    tenant_id: TenantId
    id: LoginEventId
    provider: str
    success: bool
    user_id: UserId | None = None
    failure_reason: str | None = None
    ip_address: str | None = None
    attempted_at: UtcDatetime = field(default_factory=utc_now)
