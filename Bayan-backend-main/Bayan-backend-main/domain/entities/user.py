"""Pure domain entity for the central user account."""

from __future__ import annotations

from dataclasses import dataclass, field

from domain.entities.user_profile import UserProfile
from domain.value_objects.user_status import UserStatus
from shared.ids import TenantId, UserId
from shared.time_utils import UtcDatetime, utc_now


@dataclass(frozen=True)
class User:
    """Central user account entity."""

    # ── Tenant ────────────────────────────────────────────────
    tenant_id: TenantId

    # ── Identity ──────────────────────────────────────────────
    id: UserId
    display_name: str = ""
    avatar_url: str | None = None

    # ── Email (S5) ────────────────────────────────────────────
    email: str | None = None
    email_verified: bool = False
    password_hash: str | None = None

    # ── Status ────────────────────────────────────────────────
    status: UserStatus = UserStatus.UNVERIFIED
    language: str = "ar"

    # ── Timestamps ────────────────────────────────────────────
    created_at: UtcDatetime = field(default_factory=utc_now)
    updated_at: UtcDatetime = field(default_factory=utc_now)
    deleted_at: UtcDatetime | None = None

    # ── Pending email change (Phase 3.2) ──────────────────────
    pending_email: str | None = None
    pending_email_code: str | None = None
    pending_email_code_expires_at: UtcDatetime | None = None

    # ── Legacy backward-compat fields ─────────────────────────
    profile: UserProfile | None = None

    # ── Factory ────────────────────────────────────────────────

    @classmethod
    def new(
        cls,
        user_id: UserId,
        *,
        tenant_id: TenantId,
        display_name: str = "",
        language: str = "ar",
        email: str | None = None,
        email_verified: bool = False,
    ) -> User:
        """Create a new user — H-007: do NOT auto-verify email.

        OAuth/Telegram users must still verify their email before being
        granted full access.  The status is set to ACTIVE (so the account
        is usable for basic operations) but ``email_verified`` is False.

        When the upstream OAuth provider (e.g. Google) has already verified
        the email, callers may pass ``email`` and ``email_verified=True``.
        """
        now = utc_now()
        return cls(
            tenant_id=tenant_id,
            id=user_id,
            display_name=display_name,
            email=email,
            email_verified=email_verified,
            status=UserStatus.ACTIVE,
            language=language,
            created_at=now,
            updated_at=now,
            deleted_at=None,
        )

    # ── Domain commands ───────────────────────────────────────

    def verify_email(self) -> User:
        return User(
            tenant_id=self.tenant_id,
            id=self.id,
            display_name=self.display_name,
            avatar_url=self.avatar_url,
            email=self.email,
            email_verified=True,
            password_hash=self.password_hash,
            status=UserStatus.ACTIVE,
            language=self.language,
            created_at=self.created_at,
            updated_at=utc_now(),
            deleted_at=self.deleted_at,
        )

    # ── Domain queries ────────────────────────────────────────

    @property
    def is_banned(self) -> bool:
        return self.status is UserStatus.BANNED

    @property
    def is_pending_deletion(self) -> bool:
        return self.status is UserStatus.PENDING_DELETION

    @property
    def is_active(self) -> bool:
        return self.status is UserStatus.ACTIVE and self.email_verified

    # ── Domain behaviour ──────────────────────────────────────

    def ban(self) -> User:
        return User(
            tenant_id=self.tenant_id,
            id=self.id,
            display_name=self.display_name,
            avatar_url=self.avatar_url,
            email=self.email,
            email_verified=self.email_verified,
            password_hash=self.password_hash,
            status=UserStatus.BANNED,
            language=self.language,
            created_at=self.created_at,
            updated_at=utc_now(),
            deleted_at=None,
        )

    def unban(self) -> User:
        return User(
            tenant_id=self.tenant_id,
            id=self.id,
            display_name=self.display_name,
            avatar_url=self.avatar_url,
            email=self.email,
            email_verified=self.email_verified,
            password_hash=self.password_hash,
            status=UserStatus.ACTIVE,
            language=self.language,
            created_at=self.created_at,
            updated_at=utc_now(),
            deleted_at=None,
        )

    def request_deletion(self) -> User:
        now = utc_now()
        return User(
            tenant_id=self.tenant_id,
            id=self.id,
            display_name=self.display_name,
            avatar_url=self.avatar_url,
            email=self.email,
            email_verified=self.email_verified,
            password_hash=self.password_hash,
            status=UserStatus.PENDING_DELETION,
            language=self.language,
            created_at=self.created_at,
            updated_at=now,
            deleted_at=now,
        )

    def restore(self) -> User:
        if self.status is not UserStatus.PENDING_DELETION:
            return self
        return User(
            tenant_id=self.tenant_id,
            id=self.id,
            display_name=self.display_name,
            avatar_url=self.avatar_url,
            email=self.email,
            email_verified=self.email_verified,
            password_hash=self.password_hash,
            status=UserStatus.ACTIVE,
            language=self.language,
            created_at=self.created_at,
            updated_at=utc_now(),
            deleted_at=None,
        )

    def with_password_hash(self, new_hash: str) -> User:
        return User(
            tenant_id=self.tenant_id,
            id=self.id,
            display_name=self.display_name,
            avatar_url=self.avatar_url,
            email=self.email,
            email_verified=self.email_verified,
            password_hash=new_hash,
            status=self.status,
            language=self.language,
            created_at=self.created_at,
            updated_at=utc_now(),
            deleted_at=self.deleted_at,
        )

    def with_pending_email(self, email: str, code: str, expires_at: UtcDatetime) -> User:
        return User(
            tenant_id=self.tenant_id,
            id=self.id,
            display_name=self.display_name,
            avatar_url=self.avatar_url,
            email=self.email,
            email_verified=self.email_verified,
            password_hash=self.password_hash,
            status=self.status,
            language=self.language,
            created_at=self.created_at,
            updated_at=utc_now(),
            deleted_at=self.deleted_at,
            pending_email=email,
            pending_email_code=code,
            pending_email_code_expires_at=expires_at,
        )

    def confirm_email_change(self, new_email: str) -> User:
        return User(
            tenant_id=self.tenant_id,
            id=self.id,
            display_name=self.display_name,
            avatar_url=self.avatar_url,
            email=new_email,
            email_verified=True,
            password_hash=self.password_hash,
            status=self.status,
            language=self.language,
            created_at=self.created_at,
            updated_at=utc_now(),
            deleted_at=self.deleted_at,
        )

    def with_avatar_url(self, avatar_url: str) -> User:
        return User(
            tenant_id=self.tenant_id,
            id=self.id,
            display_name=self.display_name,
            avatar_url=avatar_url,
            email=self.email,
            email_verified=self.email_verified,
            password_hash=self.password_hash,
            status=self.status,
            language=self.language,
            created_at=self.created_at,
            updated_at=utc_now(),
            deleted_at=self.deleted_at,
        )
