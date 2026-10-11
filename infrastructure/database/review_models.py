from __future__ import annotations

from datetime import UTC, datetime

from sqlalchemy import DateTime, ForeignKey, Index, Integer, String, Text, UniqueConstraint, func
from sqlalchemy import text as sa_text
from sqlalchemy.orm import Mapped, mapped_column

from infrastructure.database.models import Base


class ReviewModel(Base):
    __tablename__ = "reviews"

    id: Mapped[str] = mapped_column(String(36), primary_key=True)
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
        nullable=False,
        index=True,
    )
    book_id: Mapped[int] = mapped_column(
        Integer, ForeignKey("books.id", ondelete="CASCADE"), nullable=False, index=True
    )
    rating: Mapped[int] = mapped_column(Integer, nullable=False)
    text: Mapped[str] = mapped_column(Text, default="", server_default="")
    helpful_count: Mapped[int] = mapped_column(Integer, default=0, server_default="0")
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        default=lambda: datetime.now(tz=UTC),
        server_default=func.now(),
        nullable=False,
    )

    __table_args__ = (
        Index("ix_reviews_book_id_created_at", "book_id", sa_text("created_at DESC")),
        UniqueConstraint("user_id", "book_id", name="uq_user_book_review"),
    )


class ReviewHelpfulModel(Base):
    __tablename__ = "review_helpful"

    tenant_id: Mapped[str] = mapped_column(
        String(36),
        ForeignKey("tenants.id"),
        default="00000000000000000000000000000000",
        server_default="00000000000000000000000000000000",
        nullable=False,
        index=True,
        comment="TenantId — SAAS Phase 1, S2",
    )
    review_id: Mapped[str] = mapped_column(
        String(36),
        ForeignKey("reviews.id", ondelete="CASCADE"),
        primary_key=True,
    )
    user_id: Mapped[str] = mapped_column(
        String(36),
        ForeignKey("user_accounts.id", ondelete="CASCADE"),
        primary_key=True,
    )
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        default=lambda: datetime.now(tz=UTC),
        server_default=func.now(),
        onupdate=lambda: datetime.now(tz=UTC),
        nullable=False,
    )
    __table_args__ = (Index("ix_review_helpful_user_id", "user_id"),)
