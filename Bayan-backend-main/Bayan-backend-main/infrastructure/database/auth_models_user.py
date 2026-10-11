"""infrastructure/database/auth_models_user.py.

SQLAlchemy ORM models for user identity, profile, and preferences.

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
    UniqueConstraint,
    func,
)
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.orm import Mapped, mapped_column, relationship

from infrastructure.database.models import Base


class UserAccountModel(Base):
    """Central user account — single source of truth for user identity.

    Maps to :class:`domain.entities.user.User`.
    """

    __tablename__ = "user_accounts"

    id: Mapped[str] = mapped_column(String(36), primary_key=True, comment="UUID-4 hex (UserId)")
    tenant_id: Mapped[str] = mapped_column(
        String(36),
        ForeignKey("tenants.id"),
        default="00000000000000000000000000000000",
        index=True,
        comment="TenantId — SAAS Phase 1, S2",
    )
    display_name: Mapped[str] = mapped_column(String(255), default="", server_default="")
    avatar_url: Mapped[str | None] = mapped_column(String(1024))
    email: Mapped[str | None] = mapped_column(
        String(320),
        nullable=True,
        index=True,
        comment="Verified email (S5)",
    )
    email_verified: Mapped[bool] = mapped_column(
        Boolean,
        default=False,
        server_default="false",
        comment="Email verified flag (S5)",
    )
    password_hash: Mapped[str | None] = mapped_column(
        String(256),
        nullable=True,
        comment="Argon2 password hash (S5)",
    )
    status: Mapped[str] = mapped_column(
        String(20),
        default="unverified",
        server_default="unverified",
        comment="unverified | active | banned | pending_deletion",
    )
    language: Mapped[str] = mapped_column(String(10), default="ar", server_default="ar")
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        default=lambda: datetime.now(tz=UTC),
        server_default=func.now(),
        nullable=False,
    )
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        default=lambda: datetime.now(tz=UTC),
        server_default=func.now(),
        onupdate=lambda: datetime.now(tz=UTC),
        nullable=False,
    )
    deleted_at: Mapped[datetime | None] = mapped_column(
        DateTime,
        comment="Set when status → pending_deletion; 30-day grace period.",
    )
    pending_email: Mapped[str | None] = mapped_column(
        String(320),
        nullable=True,
        comment="New email awaiting verification (Phase 3.2)",
    )
    pending_email_code: Mapped[str | None] = mapped_column(
        String(10),
        nullable=True,
        comment="Verification code for the pending email",
    )
    pending_email_code_expires_at: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True),
        nullable=True,
        comment="Expiry of the pending email verification code",
    )

    # Relationships
    profile: Mapped[UserProfileModel | None] = relationship(
        "UserProfileModel",
        back_populates="user",
        uselist=False,
        cascade="all, delete-orphan",
        lazy="selectin",
    )
    identities: Mapped[list[UserIdentityModel]] = relationship(
        "UserIdentityModel",
        back_populates="user",
        cascade="all, delete-orphan",
        lazy="selectin",
    )
    sessions: Mapped[list[Any]] = relationship(
        "UserSessionModel",
        back_populates="user",
        cascade="all, delete-orphan",
    )
    login_events: Mapped[list[Any]] = relationship(
        "LoginEventModel",
        back_populates="user",
        cascade="all, delete-orphan",
    )
    roles: Mapped[list[Any]] = relationship(
        "RoleModel",
        secondary="user_roles",
        back_populates="users",
        lazy="selectin",
    )
    saved_books: Mapped[list[Any]] = relationship(
        "SavedBookModel",
        back_populates="user",
    )
    collections: Mapped[list[Any]] = relationship(
        "CollectionModel",
        back_populates="user",
    )
    recently_viewed: Mapped[list[Any]] = relationship(
        "RecentlyViewModel",
        back_populates="user",
    )

    def __repr__(self) -> str:
        return f"<UserAccountModel id={self.id!r} status={self.status!r}>"


class UserProfileModel(Base):
    """User bio, preferences, and notification settings.

    Maps to :class:`domain.entities.user_profile.UserProfile`.
    One-to-one with ``user_accounts``.
    """

    __tablename__ = "user_profiles"

    user_id: Mapped[str] = mapped_column(
        String(36),
        ForeignKey("user_accounts.id", ondelete="CASCADE"),
        primary_key=True,
    )
    tenant_id: Mapped[str] = mapped_column(
        String(36),
        default="00000000000000000000000000000000",
        comment="TenantId — SAAS Phase 1, S2",
    )
    bio: Mapped[str | None] = mapped_column(Text)
    country: Mapped[str | None] = mapped_column(String(100))
    timezone: Mapped[str | None] = mapped_column(String(50))
    preferences: Mapped[dict | None] = mapped_column(JSONB, default=dict, server_default="{}")
    notification_settings: Mapped[dict | None] = mapped_column(
        JSONB,
        default=dict,
        server_default="{}",
    )
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        default=lambda: datetime.now(tz=UTC),
        server_default=func.now(),
        nullable=False,
    )
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        default=lambda: datetime.now(tz=UTC),
        server_default=func.now(),
        onupdate=lambda: datetime.now(tz=UTC),
        nullable=False,
    )

    user: Mapped[UserAccountModel] = relationship(
        "UserAccountModel",
        back_populates="profile",
    )

    def __repr__(self) -> str:
        return f"<UserProfileModel user_id={self.user_id!r}>"


class UserIdentityModel(Base):
    """A linked identity from an external auth provider.

    Maps to :class:`domain.entities.user_identity.UserIdentity`.
    One ``user_accounts`` row MAY have multiple identities; one identity
    MUST belong to exactly one user account.
    """

    __tablename__ = "user_identities"

    id: Mapped[str] = mapped_column(String(36), primary_key=True, comment="UUID-4 hex (IdentityId)")
    tenant_id: Mapped[str] = mapped_column(
        String(36),
        default="00000000000000000000000000000000",
        server_default="00000000000000000000000000000000",
        nullable=False,
        comment="TenantId — SAAS Phase 1, S2",
    )
    user_id: Mapped[str] = mapped_column(
        String(36),
        ForeignKey("user_accounts.id", ondelete="CASCADE"),
        index=True,
        nullable=False,
    )
    provider: Mapped[str] = mapped_column(
        String(50),
        nullable=False,
        comment="telegram | google | email",
    )
    provider_identity: Mapped[str] = mapped_column(
        String(255),
        nullable=False,
        comment="Provider-side user ID (TelegramId, GoogleSub, email address)",
    )
    provider_email: Mapped[str | None] = mapped_column(
        String(255),
        comment="Email from the provider (if available)",
    )
    is_verified: Mapped[bool] = mapped_column(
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

    __table_args__ = (
        Index("idx_user_identities_tenant_id", "tenant_id"),
        UniqueConstraint(
            "tenant_id",
            "provider",
            "provider_identity",
            name="uq_identity_provider",
        ),
    )

    user: Mapped[UserAccountModel] = relationship(
        "UserAccountModel",
        back_populates="identities",
    )

    def __repr__(self) -> str:
        return (
            f"<UserIdentityModel id={self.id!r} provider={self.provider!r}"
            f" provider_identity={self.provider_identity!r}>"
        )


class UserPreferencesModel(Base):
    """Extended user preferences stored as JSONB."""

    __tablename__ = "user_preferences"

    user_id: Mapped[str] = mapped_column(
        String(36),
        ForeignKey("user_accounts.id", ondelete="CASCADE"),
        primary_key=True,
    )
    tenant_id: Mapped[str] = mapped_column(
        String(36),
        default="00000000000000000000000000000000",
    )
    prefs: Mapped[dict | None] = mapped_column(
        JSONB,
        default=dict,
        server_default="{}",
        comment="JSONB blob of user preferences",
    )
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        default=lambda: datetime.now(tz=UTC),
        server_default=func.now(),
        nullable=False,
    )
