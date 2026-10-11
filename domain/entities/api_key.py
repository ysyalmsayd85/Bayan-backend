"""Pure domain entity for API keys.

SAAS TRANSFORMATION — Phase 3, S14

An API key is a frozen dataclass representing a scoped, revocable
credential for programmatic API access.  The raw plaintext key is
shown exactly once on creation; the persisted form stores only the
SHA-256 hash.
"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime

from domain.value_objects.api_key_scope import ApiKeyScope
from shared.ids import TenantId, UserId
from shared.time_utils import utc_now


@dataclass(frozen=True, slots=True, kw_only=True)
class ApiKey:
    id: str
    tenant_id: TenantId
    created_by: UserId
    name: str
    key_hash: str
    key_prefix: str
    scopes: frozenset[ApiKeyScope]
    is_active: bool
    created_at: datetime
    last_used_at: datetime | None
    expires_at: datetime | None

    @staticmethod
    def generate_key_prefix(full_key: str) -> str:
        return full_key[:16] + "..."

    def revoke(self) -> ApiKey:
        return ApiKey(
            id=self.id,
            tenant_id=self.tenant_id,
            created_by=self.created_by,
            name=self.name,
            key_hash=self.key_hash,
            key_prefix=self.key_prefix,
            scopes=self.scopes,
            is_active=False,
            created_at=self.created_at,
            last_used_at=self.last_used_at,
            expires_at=self.expires_at,
        )

    def mark_used(self) -> ApiKey:
        return ApiKey(
            id=self.id,
            tenant_id=self.tenant_id,
            created_by=self.created_by,
            name=self.name,
            key_hash=self.key_hash,
            key_prefix=self.key_prefix,
            scopes=self.scopes,
            is_active=self.is_active,
            created_at=self.created_at,
            last_used_at=utc_now(),
            expires_at=self.expires_at,
        )
