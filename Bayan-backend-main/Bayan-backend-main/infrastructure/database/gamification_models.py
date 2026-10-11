"""SQLAlchemy ORM models for gamification."""

from __future__ import annotations

from datetime import date, datetime

import sqlalchemy as sa
from sqlalchemy import DateTime, Integer, String, Text
from sqlalchemy.orm import Mapped, mapped_column

from infrastructure.database.models import Base


class UserGamificationModel(Base):
    __tablename__ = "user_gamification"

    user_id: Mapped[str] = mapped_column(
        String(36),
        sa.ForeignKey("user_accounts.id", ondelete="CASCADE"),
        primary_key=True,
    )
    tenant_id: Mapped[str] = mapped_column(
        String(36),
        sa.ForeignKey("tenants.id"),
        default="00000000000000000000000000000000",
        server_default="00000000000000000000000000000000",
        nullable=False,
        index=True,
        comment="TenantId — SAAS Phase 1, S2",
    )
    current_streak: Mapped[int] = mapped_column(Integer, server_default=sa.text("0"), nullable=False)
    longest_streak: Mapped[int] = mapped_column(Integer, server_default=sa.text("0"), nullable=False)
    total_points: Mapped[int] = mapped_column(Integer, server_default=sa.text("0"), nullable=False)
    last_active_date: Mapped[date | None] = mapped_column(sa.Date(), nullable=True)
    created_at: Mapped[datetime] = mapped_column(
        DateTime,
        server_default=sa.func.now(),
        nullable=False,
    )
    updated_at: Mapped[datetime] = mapped_column(
        DateTime,
        server_default=sa.func.now(),
        nullable=False,
    )


class DailyCheckinModel(Base):
    __tablename__ = "daily_checkins"

    id: Mapped[str] = mapped_column(String(36), primary_key=True, comment="UUID-4 hex")
    tenant_id: Mapped[str] = mapped_column(
        String(36),
        sa.ForeignKey("tenants.id"),
        default="00000000000000000000000000000000",
        server_default="00000000000000000000000000000000",
        nullable=False,
        index=True,
        comment="TenantId — SAAS Phase 1, S2",
    )
    user_id: Mapped[str] = mapped_column(
        String(36),
        sa.ForeignKey("user_accounts.id", ondelete="CASCADE"),
        nullable=False,
        index=True,
    )
    checkin_date: Mapped[date] = mapped_column(sa.Date(), nullable=False, index=True)
    points_earned: Mapped[int] = mapped_column(Integer, server_default=sa.text("10"), nullable=False)
    created_at: Mapped[datetime] = mapped_column(
        DateTime,
        server_default=sa.func.now(),
        nullable=False,
    )

    __table_args__ = (sa.UniqueConstraint("tenant_id", "user_id", "checkin_date", name="uq_daily_checkins_user_date"),)


class AchievementModel(Base):
    __tablename__ = "achievements"

    id: Mapped[str] = mapped_column(String(36), primary_key=True, comment="UUID-4 hex")
    key: Mapped[str] = mapped_column(String(50), nullable=False)
    tenant_id: Mapped[str] = mapped_column(
        String(36),
        sa.ForeignKey("tenants.id"),
        default="00000000000000000000000000000000",
        server_default="00000000000000000000000000000000",
        nullable=False,
        index=True,
        comment="TenantId — SAAS Phase 1, S2",
    )
    title: Mapped[str] = mapped_column(String(255), nullable=False)
    description: Mapped[str] = mapped_column(Text, server_default="", nullable=False)
    icon: Mapped[str | None] = mapped_column(String(100), nullable=True)
    points: Mapped[int] = mapped_column(Integer, server_default=sa.text("100"), nullable=False)
    created_at: Mapped[datetime] = mapped_column(
        DateTime,
        server_default=sa.func.now(),
        nullable=False,
    )

    __table_args__ = (sa.UniqueConstraint("tenant_id", "key", name="uq_achievements_tenant_key"),)


class UserAchievementModel(Base):
    __tablename__ = "user_achievements"

    user_id: Mapped[str] = mapped_column(
        String(36),
        sa.ForeignKey("user_accounts.id", ondelete="CASCADE"),
        primary_key=True,
    )
    tenant_id: Mapped[str] = mapped_column(
        String(36),
        sa.ForeignKey("tenants.id"),
        default="00000000000000000000000000000000",
        server_default="00000000000000000000000000000000",
        nullable=False,
        index=True,
        comment="TenantId — SAAS Phase 1, S2",
    )
    achievement_id: Mapped[str] = mapped_column(
        String(36),
        sa.ForeignKey("achievements.id", ondelete="CASCADE"),
        primary_key=True,
    )
    earned_at: Mapped[datetime] = mapped_column(
        DateTime,
        server_default=sa.func.now(),
        nullable=False,
    )
