"""RecoveryCode — one-time 2FA recovery code.

Phase 3.3 — Two-Factor Authentication.
"""

from __future__ import annotations

from dataclasses import dataclass, field

from shared.ids import RecoveryCodeId, UserId
from shared.time_utils import UtcDatetime, utc_now


@dataclass(frozen=True, slots=True, kw_only=True)
class RecoveryCode:
    """A single-use recovery code for 2FA fallback."""

    id: RecoveryCodeId
    user_id: UserId
    code_hash: str
    used: bool = False
    created_at: UtcDatetime = field(default_factory=utc_now)

    def mark_used(self) -> RecoveryCode:
        return RecoveryCode(
            id=self.id,
            user_id=self.user_id,
            code_hash=self.code_hash,
            used=True,
            created_at=self.created_at,
        )
