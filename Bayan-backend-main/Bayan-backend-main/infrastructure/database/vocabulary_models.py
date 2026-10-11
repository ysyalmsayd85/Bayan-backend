"""SQLAlchemy ORM models for the vocabulary / SRS (spaced repetition) feature.

BAYAN_COMPREHENSIVE_REMEDIATION_PLAN — Stage 2.1
────────────────────────────────────────────────
``vocabulary_words``  — one row per saved word per user.
``vocabulary_reviews`` — one row per SRS review answer (audit/history trail).

Both tables follow the SAAS tenancy conventions (``tenant_id`` FK to
``tenants``, all-zero system tenant default) and the user-scoping convention
(``user_id`` FK to ``user_accounts`` with CASCADE deletion).
"""

from __future__ import annotations

from datetime import UTC, datetime

from sqlalchemy import DateTime, Float, ForeignKey, Index, Integer, String, Text, func, text
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.orm import Mapped, mapped_column

from infrastructure.database.models import Base

ZERO_TENANT = "00000000000000000000000000000000"


class VocabularyWordModel(Base):
    __tablename__ = "vocabulary_words"

    id: Mapped[str] = mapped_column(String(36), primary_key=True, comment="UUID-4 hex")
    tenant_id: Mapped[str] = mapped_column(
        String(36),
        ForeignKey("tenants.id"),
        default=ZERO_TENANT,
        server_default=text(f"'{ZERO_TENANT}'"),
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
    word: Mapped[str] = mapped_column(String(200), nullable=False)
    translation: Mapped[str] = mapped_column(Text, nullable=False)
    source_language: Mapped[str] = mapped_column(String(10), nullable=False, server_default=text("'ar'"))
    target_language: Mapped[str] = mapped_column(String(10), nullable=False, server_default=text("'en'"))
    book_id: Mapped[int | None] = mapped_column(
        Integer, ForeignKey("books.id", ondelete="SET NULL"), nullable=True, index=True
    )
    book_title: Mapped[str | None] = mapped_column(String(500), nullable=True)
    sentence: Mapped[str | None] = mapped_column(Text, nullable=True)
    paragraph_index: Mapped[int | None] = mapped_column(Integer, nullable=True)
    page: Mapped[int | None] = mapped_column(Integer, nullable=True)
    anchor: Mapped[dict | None] = mapped_column(JSONB, nullable=True)
    chapter_title: Mapped[str | None] = mapped_column(String(500), nullable=True)
    phonetic: Mapped[str | None] = mapped_column(String(255), nullable=True)
    part_of_speech: Mapped[str | None] = mapped_column(String(50), nullable=True)
    audio_urls: Mapped[dict | None] = mapped_column(JSONB, nullable=True)

    # ── SRS state (SM-2 variant, mirrors frontend lib/utils/srs.ts) ──
    status: Mapped[str] = mapped_column(String(20), nullable=False, server_default=text("'new'"))
    difficulty: Mapped[float] = mapped_column(Float, nullable=False, server_default=text("0"))
    ease_factor: Mapped[float] = mapped_column(Float, nullable=False, server_default=text("2.5"))
    interval: Mapped[int] = mapped_column(Integer, nullable=False, server_default=text("0"))
    repetitions: Mapped[int] = mapped_column(Integer, nullable=False, server_default=text("0"))
    next_review_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        default=lambda: datetime.now(tz=UTC),
        server_default=func.now(),
        nullable=False,
    )
    last_review_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    last_answer: Mapped[str | None] = mapped_column(String(20), nullable=True)
    review_count: Mapped[int] = mapped_column(Integer, nullable=False, server_default=text("0"))
    correct_count: Mapped[int] = mapped_column(Integer, nullable=False, server_default=text("0"))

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

    __table_args__ = (
        Index("ix_vocabulary_words_user_next_review", "user_id", text("next_review_at ASC")),
        Index("ix_vocabulary_words_user_status", "user_id", "status"),
    )

    def __repr__(self) -> str:
        return f"<VocabularyWordModel id={self.id!r} word={self.word!r} status={self.status!r}>"


class VocabularyReviewModel(Base):
    __tablename__ = "vocabulary_reviews"

    id: Mapped[str] = mapped_column(String(36), primary_key=True, comment="UUID-4 hex")
    tenant_id: Mapped[str] = mapped_column(
        String(36),
        ForeignKey("tenants.id"),
        default=ZERO_TENANT,
        server_default=text(f"'{ZERO_TENANT}'"),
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
    word_id: Mapped[str] = mapped_column(
        String(36),
        ForeignKey("vocabulary_words.id", ondelete="CASCADE"),
        nullable=False,
        index=True,
    )
    quality: Mapped[str] = mapped_column(String(20), nullable=False, comment="'again' | 'hard' | 'good' | 'easy'")
    reviewed_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        default=lambda: datetime.now(tz=UTC),
        server_default=func.now(),
        nullable=False,
    )

    __table_args__ = (Index("ix_vocabulary_reviews_user_date", "user_id", text("reviewed_at DESC")),)

    def __repr__(self) -> str:
        return f"<VocabularyReviewModel id={self.id!r} word_id={self.word_id!r} quality={self.quality!r}>"
