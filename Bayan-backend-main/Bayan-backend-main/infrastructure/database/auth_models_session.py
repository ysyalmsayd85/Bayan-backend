"""infrastructure/database/auth_models_session.py.

SQLAlchemy ORM models for sessions, login events, 2FA, and recovery codes.

Extracted from auth_models.py (660-line god object) in Stage 2.3.
"""

from __future__ import annotations

from datetime import UTC, datetime
from typing import Any

from sqlalchemy import (
    Boolean,
    DateTime,
    ForeignKey,
    Index,
    String,
    Text,
    func,
    text,
)
from sqlalchemy.orm import Mapped, mapped_column, relationship

from infrastructure.database.models import Base


class UserSessionModel(Base):
    """An authenticated device/browser session.

    Maps to :class:`domain.entities.user_session.UserSession`.
    Sessions are issued with a refresh token that can be revoked.
    """

    __tablename__ = "user_sessions"

    id: Mapped[str] = mapped_column(String(36), primary_key=True, comment="UUID-4 hex (SessionId)")
    tenant_id: Mapped[str] = mapped_column(
        String(36),
        ForeignKey("tenants.id"),
        default="00000000000000000000000000000000",
        index=True,
        comment="TenantId — SAAS Phase 1, S2",
    )
    user_id: Mapped[str] = mapped_column(
        String(36),
        ForeignKey("user_accounts.id", ondelete="CASCADE"),
        index=True,
        nullable=False,
    )
    device_name: Mapped[str | None] = mapped_column(String(255))
    platform: Mapped[str | None] = mapped_column(String(50))
    refresh_token_hash: Mapped[str] = mapped_column(
        String(200),
        nullable=False,
        comment="Hash of the refresh token (Argon2id encoded ~116 chars, padded to 200)",
    )
    ip_address: Mapped[str | None] = mapped_column(String(45))
    user_agent: Mapped[str | None] = mapped_column(Text)
    issued_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        default=lambda: datetime.now(tz=UTC),
        server_default=func.now(),
        nullable=False,
    )
    expires_at: Mapped[datetime] = mapped_column(
        DateTime,
        nullable=False,
    )
    revoked_at: Mapped[datetime | None] = mapped_column(
        DateTime,
        comment="Set when session is explicitly revoked",
    )
    last_seen_at: Mapped[datetime | None] = mapped_column(
        DateTime,
        comment="Last request timestamp",
    )

    user: Mapped[Any] = relationship(
        "UserAccountModel",
        back_populates="sessions",
    )

    def __repr__(self) -> str:
        return f"<UserSessionModel id={self.id!r} user_id={self.user_id!r} expires_at={self.expires_at!r}>"


class LoginEventModel(Base):
    """An authentication attempt audit record.

    Maps to :class:`domain.entities.login_event.LoginEvent`.
    Records every login attempt (success or failure) for security auditing
    and rate-limit enforcement.
    """

    __tablename__ = "login_events"

    id: Mapped[str] = mapped_column(String(36), primary_key=True, comment="UUID-4 hex (LoginEventId)")
    tenant_id: Mapped[str] = mapped_column(
        String(36),
        ForeignKey("tenants.id"),
        default="00000000000000000000000000000000",
        index=True,
        comment="TenantId — SAAS Phase 1, S2",
    )
    user_id: Mapped[str | None] = mapped_column(
        String(36),
        ForeignKey("user_accounts.id", ondelete="SET NULL"),
        index=True,
        comment="UserId if resolved; NULL if provider lookup failed",
    )
    provider: Mapped[str] = mapped_column(
        String(50),
        nullable=False,
        comment="telegram | google | email",
    )
    success: Mapped[bool] = mapped_column(
        Boolean,
        nullable=False,
    )
    failure_reason: Mapped[str | None] = mapped_column(
        String(255),
        comment="Human-readable reason when success=False",
    )
    ip_address: Mapped[str | None] = mapped_column(String(45))
    attempted_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        default=lambda: datetime.now(tz=UTC),
        server_default=func.now(),
        nullable=False,
        index=True,
    )

    __table_args__ = (Index("ix_login_events_user_id_attempted_at", "user_id", text("attempted_at DESC")),)

    user: Mapped[Any] = relationship(
        "UserAccountModel",
        back_populates="login_events",
    )

    def __repr__(self) -> str:
        return f"<LoginEventModel id={self.id!r} provider={self.provider!r} success={self.success}>"


class UserTotpModel(Base):
    """TOTP 2FA configuration for a user.

    One-to-one with ``user_accounts``.
    """

    __tablename__ = "user_totp"

    user_id: Mapped[str] = mapped_column(
        String(36),
        ForeignKey("user_accounts.id", ondelete="CASCADE"),
        primary_key=True,
    )
    tenant_id: Mapped[str] = mapped_column(
        String(36),
        ForeignKey("tenants.id"),
        default="00000000000000000000000000000000",
        index=True,
        comment="TenantId — SAAS Phase 1, S2",
    )
    secret_encrypted: Mapped[str] = mapped_column(
        Text,
        nullable=False,
        comment="AES-encrypted TOTP secret",
    )
    enabled: Mapped[bool] = mapped_column(
        Boolean,
        default=False,
        server_default="false",
        comment="True once the user has confirmed a valid TOTP code",
    )
    confirmed_at: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True),
        nullable=True,
    )
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        default=lambda: datetime.now(tz=UTC),
        server_default=func.now(),
        nullable=False,
    )

    def __repr__(self) -> str:
        return f"<UserTotpModel user_id={self.user_id!r} enabled={self.enabled}>"


class RecoveryCodeModel(Base):
    """A single-use recovery code for 2FA fallback."""

    __tablename__ = "recovery_codes"

    id: Mapped[str] = mapped_column(
        String(36),
        primary_key=True,
        comment="UUID-4 hex",
    )
    tenant_id: Mapped[str] = mapped_column(
        String(36),
        ForeignKey("tenants.id"),
        default="00000000000000000000000000000000",
        server_default="00000000000000000000000000000000",
        nullable=False,
        index=True,
        comment="TenantId — SAAS Phase 1, S2",
    )
    user_id: Mapped[str] = mapped_column(
        String(36),
        ForeignKey("user_accounts.id", ondelete="CASCADE"),
        index=True,
        nullable=False,
    )
    code_hash: Mapped[str] = mapped_column(
        String(256),
        nullable=False,
        comment="Argon2 hash of the recovery code",
    )
    used: Mapped[bool] = mapped_column(
        Boolean,
        default=False,
        server_default="false",
    )
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        default=lambda: datetime.now(tz=UTC),
        server_default=func.now(),
        nullable=False,
    )

    def __repr__(self) -> str:
        return f"<RecoveryCodeModel id={self.id!r} user_id={self.user_id!r} used={self.used}>"
