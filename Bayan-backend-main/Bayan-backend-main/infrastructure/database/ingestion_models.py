"""SQLAlchemy ORM model for book ingestion jobs.

Tracks the lifecycle of each file submitted through the bulk ingestion
pipeline: pending → processing → published | needs_review | duplicate | failed.
"""

from __future__ import annotations

from datetime import datetime

from sqlalchemy import DateTime, Float, ForeignKey, Index, Integer, String, Text, text
from sqlalchemy.orm import Mapped, mapped_column

from infrastructure.database.models import Base


class BookIngestionJobModel(Base):
    __tablename__ = "book_ingestion_jobs"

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
    object_key: Mapped[str] = mapped_column(Text, nullable=False)
    original_filename: Mapped[str] = mapped_column(Text, nullable=False)
    size_bytes: Mapped[int] = mapped_column(Integer, nullable=False)
    status: Mapped[str] = mapped_column(String(50), nullable=False, default="pending", index=True)
    kind: Mapped[str] = mapped_column(String(20), nullable=False, default="file", server_default=text("'file'"))
    parent_job_id: Mapped[str | None] = mapped_column(String(36), nullable=True, index=True)
    classification_hint: Mapped[str | None] = mapped_column(Text, nullable=True)
    extracted_title: Mapped[str | None] = mapped_column(Text, nullable=True)
    extracted_author: Mapped[str | None] = mapped_column(Text, nullable=True)
    category_id: Mapped[int | None] = mapped_column(
        Integer,
        ForeignKey("categories.id", ondelete="SET NULL"),
        nullable=True,
    )
    classification_confidence: Mapped[float | None] = mapped_column(Float, nullable=True)
    book_id: Mapped[int | None] = mapped_column(
        Integer,
        ForeignKey("books.id", ondelete="SET NULL"),
        nullable=True,
    )
    error_detail: Mapped[str | None] = mapped_column(Text, nullable=True)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=text("CURRENT_TIMESTAMP"), nullable=False
    )
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        server_default=text("CURRENT_TIMESTAMP"),
        onupdate=text("CURRENT_TIMESTAMP"),
        nullable=False,
    )

    __table_args__ = (Index("ix_book_ingestion_jobs_status_created_at", "status", text("created_at")),)

    def __repr__(self) -> str:
        return (
            f"<BookIngestionJobModel id={self.id!r}"
            f" kind={self.kind!r}"
            f" status={self.status!r}"
            f" filename={self.original_filename!r}>"
        )
