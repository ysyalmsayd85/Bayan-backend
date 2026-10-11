"""UserIdentity — a provider-linked identity for a central User.

BAYAN AUTH MIGRATION
────────────────────
"""

from __future__ import annotations

from dataclasses import dataclass, field

from shared.ids import IdentityId, TenantId, UserId
from shared.time_utils import UtcDatetime, utc_now


@dataclass(frozen=True, slots=True, kw_only=True)
class UserIdentity:
    """A linked identity from an external authentication provider."""

    tenant_id: TenantId
    id: IdentityId
    user_id: UserId
    provider: str
    provider_identity: str
    created_at: UtcDatetime = field(default_factory=utc_now)
    updated_at: UtcDatetime = field(default_factory=utc_now)
