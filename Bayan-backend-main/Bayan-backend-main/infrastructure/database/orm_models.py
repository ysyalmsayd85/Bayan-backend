"""Consolidated SQLAlchemy ORM models — single import point for all tables.

SAAS TRANSFORMATION — Phase 1, S8
──────────────────────────────────
Re-exports models from auth_models, tenant_models, and book_models, and
defines models for the legacy tables that were previously accessed only
via asyncpg raw SQL (admins, admin_audit_log, daily_download_queue,
users_profiles, banned_users, notification_outbox).

**All legacy models in this file are DEPRECATED.**  See individual class
docstrings for migration guidance.  They are retained for backward
compatibility and will be removed once all adapters use the new auth/RBAC
tables.
"""

from __future__ import annotations

from datetime import datetime

from sqlalchemy import BigInteger, DateTime, Integer, String, Text, text
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.orm import Mapped, mapped_column

# ── Re-exports from existing model modules ────────────────────────────────
from infrastructure.database.auth_models import (  # noqa: F401
    LoginEventModel,
    PermissionModel,
    RoleModel,
    RolePermissionModel,
    UserAccountModel,
    UserIdentityModel,
    UserProfileModel,
    UserRoleModel,
    UserSessionModel,
)
from infrastructure.database.billing_models import BillingEventModel  # noqa: F401
from infrastructure.database.book_models import (  # noqa: F401
    AuthorModel,
    BookModel,
    BookRequestModel,
    CategoryModel,
    DiscoverSeasonalModel,
)
from infrastructure.database.models import Base
from infrastructure.database.offline_models import OfflineDownloadModel  # noqa: F401
from infrastructure.database.push_models import PushSubscriptionModel  # noqa: F401
from infrastructure.database.tenant_models import TenantModel  # noqa: F401

# ═══════════════════════════════════════════════════════════════════════════
# Admins
# ═══════════════════════════════════════════════════════════════════════════


class AdminsModel(Base):
    """DEPRECATED — Legacy admin table (BigInteger PK).

    Use ``user_roles`` with the ``super_admin`` role instead.
    Retained for backward compatibility; will be removed once all admin
    operations use the RBAC path.
    """

    __tablename__ = "admins"

    user_id: Mapped[int] = mapped_column(BigInteger, primary_key=True)
    username: Mapped[str | None] = mapped_column(Text)
    full_name: Mapped[str | None] = mapped_column(Text)
    role: Mapped[str] = mapped_column(Text, nullable=False, server_default="sub_admin")
    permissions: Mapped[dict] = mapped_column(JSONB, default=dict)
    added_by: Mapped[int | None] = mapped_column(BigInteger)
    added_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), server_default=text("now()"))
    is_active: Mapped[bool] = mapped_column(default=True, server_default=text("true"))
    pin_hash: Mapped[str | None] = mapped_column(Text)
    pin_salt: Mapped[str | None] = mapped_column(Text)
    tenant_id: Mapped[str] = mapped_column(String(36), default="00000000000000000000000000000000")


# ═══════════════════════════════════════════════════════════════════════════
# Admin Audit Log
# ═══════════════════════════════════════════════════════════════════════════


class AdminAuditLogModel(Base):
    """DEPRECATED — Legacy admin audit trail (BigInteger actor IDs).

    Migrate to the new ``audit_events`` table with UUID-based actor references.
    Retained for historical audit data; will be removed once backfilled.
    """

    __tablename__ = "admin_audit_log"

    event_id: Mapped[str] = mapped_column(String(36), primary_key=True)
    actor_id: Mapped[int] = mapped_column(BigInteger, nullable=False)
    action: Mapped[str] = mapped_column(Text, nullable=False)
    target_id: Mapped[int | None] = mapped_column(BigInteger)
    details: Mapped[dict | None] = mapped_column(JSONB)
    timestamp: Mapped[datetime] = mapped_column(DateTime, nullable=False)
    tenant_id: Mapped[str] = mapped_column(String(36), default="00000000000000000000000000000000")
    hmac_signature: Mapped[str | None] = mapped_column(String(64), nullable=True)


# ═══════════════════════════════════════════════════════════════════════════
# Daily Download Queue
# ═══════════════════════════════════════════════════════════════════════════


class DailyQueueModel(Base):
    """DEPRECATED — Legacy download queue (BigInteger book IDs).

    Migrate to the new ``ingestion_jobs`` table with UUID-based references.
    Retained for backward compatibility; will be removed once all download
    operations use the new queue.
    """

    __tablename__ = "daily_download_queue"

    id: Mapped[str] = mapped_column(String(36), primary_key=True)
    book_id: Mapped[int | None] = mapped_column(BigInteger, nullable=True)
    source: Mapped[str] = mapped_column(Text, nullable=False)
    status: Mapped[str] = mapped_column(Text, nullable=False)
    title: Mapped[str] = mapped_column(Text, default="")
    author: Mapped[str] = mapped_column(Text, default="")
    retries: Mapped[int] = mapped_column(Integer, default=0)
    added_date: Mapped[datetime] = mapped_column(DateTime, server_default=text("CURRENT_TIMESTAMP"))
    tenant_id: Mapped[str] = mapped_column(String(36), default="00000000000000000000000000000000")


# ═══════════════════════════════════════════════════════════════════════════
# Users Profiles (legacy)
# ═══════════════════════════════════════════════════════════════════════════


class UsersProfileModel(Base):
    """DEPRECATED — Legacy Telegram profile table (BigInteger user_id).

    Use ``user_profiles`` (UUID-based) instead.
    Retained for backward compatibility with Telegram-legacy adapters;
    will be removed once fully migrated.
    """

    __tablename__ = "users_profiles"

    user_id: Mapped[int] = mapped_column(BigInteger, primary_key=True)
    username: Mapped[str | None] = mapped_column(Text)
    first_name: Mapped[str] = mapped_column(Text, nullable=False)
    last_name: Mapped[str | None] = mapped_column(Text)
    profile_jsonb: Mapped[dict | None] = mapped_column(JSONB)
    preferred_style: Mapped[str | None] = mapped_column(Text)
    favorite_genre: Mapped[str | None] = mapped_column(Text)
    joined_at: Mapped[datetime | None] = mapped_column(DateTime)
    last_seen_at: Mapped[datetime | None] = mapped_column(DateTime)
    is_banned: Mapped[bool] = mapped_column(default=False)
    tenant_id: Mapped[str] = mapped_column(String(36), default="00000000000000000000000000000000")


# ═══════════════════════════════════════════════════════════════════════════
# Banned Users
# ═══════════════════════════════════════════════════════════════════════════


class BannedUserModel(Base):
    """DEPRECATED — Legacy ban tracking (BigInteger user_id).

    Use ``user_accounts.status = 'banned'`` instead.
    Retained for historical data; will be removed once all bans are
    reflected in the central ``user_accounts`` table.
    """

    __tablename__ = "banned_users"

    user_id: Mapped[int] = mapped_column(BigInteger, primary_key=True)


# ═══════════════════════════════════════════════════════════════════════════
# Notification Outbox
# ═══════════════════════════════════════════════════════════════════════════


class NotificationOutboxModel(Base):
    """DEPRECATED — Legacy notification outbox (BIGINT user_id/book_id).

    New producers should populate ``user_id_uuid`` / ``book_id_uuid``
    (VARCHAR(36)) columns.  Existing BIGINT columns are retained for
    backward compatibility with Telegram-legacy producers.
    Will be removed once all producers use UUID-based IDs.
    """

    __tablename__ = "notification_outbox"

    id: Mapped[str] = mapped_column(String(36), primary_key=True)
    user_id: Mapped[int] = mapped_column(BigInteger, nullable=False)
    book_id: Mapped[int] = mapped_column(BigInteger, nullable=False)
    user_id_uuid: Mapped[str | None] = mapped_column(String(36), nullable=True)
    book_id_uuid: Mapped[str | None] = mapped_column(String(36), nullable=True)
    title: Mapped[str] = mapped_column(Text, default="")
    author: Mapped[str] = mapped_column(Text, default="")
    file_url: Mapped[str | None] = mapped_column(Text)
    legacy_file_id: Mapped[str | None] = mapped_column(Text)
    requested_lang: Mapped[str] = mapped_column(Text, default="ar")
    found_lang: Mapped[str] = mapped_column(Text, default="ar")
    status: Mapped[str] = mapped_column(Text, default="pending")
    attempts: Mapped[int] = mapped_column(Integer, default=0)
    created_at: Mapped[datetime] = mapped_column(DateTime, server_default=text("CURRENT_TIMESTAMP"))
    delivered_at: Mapped[datetime | None] = mapped_column(DateTime)
    tenant_id: Mapped[str] = mapped_column(String(36), default="00000000000000000000000000000000")
