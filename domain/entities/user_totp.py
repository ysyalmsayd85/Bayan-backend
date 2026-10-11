"""UserTotp — TOTP 2FA configuration for a User.

Phase 3.3 — Two-Factor Authentication.
"""

from __future__ import annotations

from dataclasses import dataclass, field

from shared.ids import UserId
from shared.time_utils import UtcDatetime, utc_now


@dataclass(frozen=True, slots=True, kw_only=True)
class UserTotp:
    """Encrypted TOTP secret and2FA status for a User."""

    user_id: UserId
    secret_encrypted: str
    enabled: bool = False
    confirmed_at: UtcDatetime | None = None
    created_at: UtcDatetime = field(default_factory=utc_now)

    @classmethod
    def new(cls, user_id: UserId, secret_encrypted: str) -> UserTotp:
        return cls(
            user_id=user_id,
            secret_encrypted=secret_encrypted,
        )

    def confirm(self) -> UserTotp:
        return UserTotp(
            user_id=self.user_id,
            secret_encrypted=self.secret_encrypted,
            enabled=True,
            confirmed_at=utc_now(),
            created_at=self.created_at,
        )

    def disable(self) -> UserTotp:
        return UserTotp(
            user_id=self.user_id,
            secret_encrypted="",
            enabled=False,
            confirmed_at=None,
            created_at=self.created_at,
        )
