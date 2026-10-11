"""UserSession — an authenticated device/browser session.

BAYAN AUTH MIGRATION
────────────────────
"""

from __future__ import annotations

from dataclasses import dataclass, field

from shared.ids import SessionId, TenantId, UserId
from shared.time_utils import UtcDatetime, utc_now


@dataclass(frozen=True, slots=True, kw_only=True)
class UserSession:
    """A single authenticated device/browser session."""

    tenant_id: TenantId
    id: SessionId
    user_id: UserId
    refresh_token_hash: str
    issued_at: UtcDatetime = field(default_factory=utc_now)
    expires_at: UtcDatetime
    revoked_at: UtcDatetime | None = None
    ip_address: str | None = None
    user_agent: str | None = None

    # ── Domain queries ────────────────────────────────────────

    @property
    def is_active(self) -> bool:
        now = utc_now()
        return self.revoked_at is None and now < self.expires_at

    @property
    def is_expired(self) -> bool:
        return utc_now() >= self.expires_at

    @property
    def is_revoked(self) -> bool:
        return self.revoked_at is not None

    # ── Domain behaviour ──────────────────────────────────────

    def revoke(self) -> UserSession:
        if self.revoked_at is not None:
            return self
        now = utc_now()
        return UserSession(
            tenant_id=self.tenant_id,
            id=self.id,
            user_id=self.user_id,
            refresh_token_hash=self.refresh_token_hash,
            issued_at=self.issued_at,
            expires_at=self.expires_at,
            revoked_at=now,
            ip_address=self.ip_address,
            user_agent=self.user_agent,
        )

    def with_new_hash(self, new_hash: str, new_expires_at: UtcDatetime) -> UserSession:
        """Rotate to a new refresh token hash.

        Preserves the previous hash in the stored value (format:
        ``new_hash:old_hash``) so that a single stale-token use after
        page-reload does not trigger reuse-detection revocation.
        """
        return UserSession(
            tenant_id=self.tenant_id,
            id=self.id,
            user_id=self.user_id,
            refresh_token_hash=f"{new_hash}:{self.refresh_token_hash}",
            issued_at=self.issued_at,
            expires_at=new_expires_at,
            revoked_at=self.revoked_at,
            ip_address=self.ip_address,
            user_agent=self.user_agent,
        )

    def with_rehashed_hash(self, new_hash: str) -> UserSession:
        """Re-hash the existing token with fresh Argon2 parameters (no rotation).

        Unlike :meth:`with_new_hash`, the stored value stays a single hash so
        the current/previous grace window is not eroded.
        """
        return UserSession(
            tenant_id=self.tenant_id,
            id=self.id,
            user_id=self.user_id,
            refresh_token_hash=new_hash,
            issued_at=self.issued_at,
            expires_at=self.expires_at,
            revoked_at=self.revoked_at,
            ip_address=self.ip_address,
            user_agent=self.user_agent,
        )
