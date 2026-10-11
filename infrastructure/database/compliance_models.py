"""SQLAlchemy ORM models for content reports and self-publishing (Phase 7)."""

from __future__ import annotations

from datetime import datetime

import sqlalchemy as sa
from sqlalchemy import DateTime, Integer, String, Text
from sqlalchemy.orm import Mapped, mapped_column

from infrastructure.database.models import Base


class ContentReportModel(Base):
    __tablename__ = "content_reports"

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
    book_id: Mapped[int | None] = mapped_column(
        Integer,
        sa.ForeignKey("books.id", ondelete="CASCADE"),
        nullable=True,
        index=True,
    )
    reporter_id: Mapped[str | None] = mapped_column(
        String(36),
        sa.ForeignKey("user_accounts.id", ondelete="SET NULL"),
        nullable=True,
        index=True,
    )
    reason: Mapped[str] = mapped_column(String(50), nullable=False)
    description: Mapped[str] = mapped_column(Text, server_default="", nullable=False)
    status: Mapped[str] = mapped_column(
        String(30),
        server_default=sa.text("'open'"),
        nullable=False,
    )
    resolved_by: Mapped[str | None] = mapped_column(String(36), nullable=True)
    resolution_note: Mapped[str] = mapped_column(Text, server_default="", nullable=False)
    created_at: Mapped[datetime] = mapped_column(
        DateTime,
        server_default=sa.func.now(),
        nullable=False,
    )
    resolved_at: Mapped[datetime | None] = mapped_column(DateTime, nullable=True)
    target_type: Mapped[str] = mapped_column(
        String(30),
        server_default=sa.text("'book'"),
        nullable=False,
    )
    target_id: Mapped[str | None] = mapped_column(String(36), nullable=True, index=True)
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        server_default=sa.func.now(),
        onupdate=sa.func.now(),
        nullable=False,
    )

    __table_args__ = (
        sa.Index("ix_content_reports_book_id_status", "book_id", "status"),
        sa.Index("ix_content_reports_status_created_at", "status", sa.text("created_at DESC")),
    )


class SelfPubSubmissionModel(Base):
    __tablename__ = "self_pub_submissions"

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
    title: Mapped[str] = mapped_column(Text, nullable=False)
    author: Mapped[str] = mapped_column(Text, nullable=False)
    description: Mapped[str] = mapped_column(Text, server_default="", nullable=False)
    tags: Mapped[str] = mapped_column(Text, server_default="", nullable=False)
    category_id: Mapped[int | None] = mapped_column(
        Integer,
        sa.ForeignKey("categories.id", ondelete="SET NULL"),
        nullable=True,
    )
    file_url: Mapped[str] = mapped_column(Text, nullable=False)
    file_size_mb: Mapped[float] = mapped_column(
        sa.Float(),
        server_default=sa.text("0"),
        nullable=False,
    )
    license_type: Mapped[str] = mapped_column(String(50), nullable=False)
    license_url: Mapped[str | None] = mapped_column(Text, nullable=True)
    status: Mapped[str] = mapped_column(
        String(30),
        server_default=sa.text("'pending'"),
        nullable=False,
    )
    reviewed_by: Mapped[str | None] = mapped_column(String(36), nullable=True)
    review_note: Mapped[str] = mapped_column(Text, server_default="", nullable=False)
    book_id: Mapped[int | None] = mapped_column(
        Integer,
        sa.ForeignKey("books.id", ondelete="SET NULL"),
        nullable=True,
    )
    created_at: Mapped[datetime] = mapped_column(
        DateTime,
        server_default=sa.func.now(),
        nullable=False,
    )
    reviewed_at: Mapped[datetime | None] = mapped_column(DateTime, nullable=True)
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        server_default=sa.func.now(),
        onupdate=sa.func.now(),
        nullable=False,
    )
