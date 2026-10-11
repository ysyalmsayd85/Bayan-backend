"""Immutable record of an administrative action for compliance / audit trails.

domain/entities/audit_event.py
──────────────────────────────────────────────────────────────────────────────

Pure domain entity — zero external dependencies.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any

from shared.ids import TenantId, UserId
from shared.time_utils import UtcDatetime, utc_now


@dataclass(frozen=True, slots=True, kw_only=True)
class AuditEvent:
    """An immutable audit-trail entry."""

    tenant_id: TenantId
    id: str
    actor_id: UserId
    action: str
    metadata: dict[str, Any] = field(default_factory=dict)
    timestamp: UtcDatetime = field(default_factory=utc_now)
    hmac_signature: str | None = None
