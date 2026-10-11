"""Create vocabulary_words and vocabulary_reviews tables (Stage 2.1 — Vocabulary/SRS).

BAYAN_COMPREHENSIVE_REMEDIATION_PLAN — Stage 2.1
────────────────────────────────────────────────
Tables:
  - ``vocabulary_words``    user-scoped word entries with SM-2 SRS state.
  - ``vocabulary_reviews``  per-answer review history trail.

Both are idempotent (``if_not_exists=True``) and follow the SAAS tenancy
conventions used by every other model module.
"""

from __future__ import annotations

import logging
from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

logger = logging.getLogger("alembic.migration.0047")

revision: str = "0047"
down_revision: str | None = "0046"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

DEFAULT_TENANT = "00000000000000000000000000000000"


def upgrade() -> None:
    op.create_table(
        "vocabulary_words",
        sa.Column("id", sa.String(36), primary_key=True, comment="UUID-4 hex"),
        sa.Column(
            "tenant_id",
            sa.String(36),
            sa.ForeignKey("tenants.id"),
            nullable=False,
            server_default=DEFAULT_TENANT,
            index=True,
            comment="TenantId — SAAS Phase 1, S2",
        ),
        sa.Column(
            "user_id",
            sa.String(36),
            sa.ForeignKey("user_accounts.id", ondelete="CASCADE"),
            nullable=False,
            index=True,
        ),
        sa.Column("word", sa.String(200), nullable=False),
        sa.Column("translation", sa.Text(), nullable=False),
        sa.Column("source_language", sa.String(10), nullable=False, server_default="ar"),
        sa.Column("target_language", sa.String(10), nullable=False, server_default="en"),
        sa.Column(
            "book_id",
            sa.Integer(),
            sa.ForeignKey("books.id", ondelete="SET NULL"),
            nullable=True,
            index=True,
        ),
        sa.Column("book_title", sa.String(500), nullable=True),
        sa.Column("sentence", sa.Text(), nullable=True),
        sa.Column("paragraph_index", sa.Integer(), nullable=True),
        sa.Column("page", sa.Integer(), nullable=True),
        sa.Column("anchor", sa.dialects.postgresql.JSONB(), nullable=True),
        sa.Column("chapter_title", sa.String(500), nullable=True),
        sa.Column("phonetic", sa.String(255), nullable=True),
        sa.Column("part_of_speech", sa.String(50), nullable=True),
        sa.Column("audio_urls", sa.dialects.postgresql.JSONB(), nullable=True),
        # ── SRS state (SM-2 variant) ──
        sa.Column("status", sa.String(20), nullable=False, server_default="new"),
        sa.Column("difficulty", sa.Float(), nullable=False, server_default="0"),
        sa.Column("ease_factor", sa.Float(), nullable=False, server_default="2.5"),
        sa.Column("interval", sa.Integer(), nullable=False, server_default="0"),
        sa.Column("repetitions", sa.Integer(), nullable=False, server_default="0"),
        sa.Column("next_review_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
        sa.Column("last_review_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("last_answer", sa.String(20), nullable=True),
        sa.Column("review_count", sa.Integer(), nullable=False, server_default="0"),
        sa.Column("correct_count", sa.Integer(), nullable=False, server_default="0"),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
        if_not_exists=True,
    )
    op.create_index(
        "ix_vocabulary_words_user_next_review",
        "vocabulary_words",
        ["user_id", sa.text("next_review_at ASC")],
        if_not_exists=True,
    )
    op.create_index("ix_vocabulary_words_user_status", "vocabulary_words", ["user_id", "status"], if_not_exists=True)

    op.create_table(
        "vocabulary_reviews",
        sa.Column("id", sa.String(36), primary_key=True, comment="UUID-4 hex"),
        sa.Column(
            "tenant_id",
            sa.String(36),
            sa.ForeignKey("tenants.id"),
            nullable=False,
            server_default=DEFAULT_TENANT,
            index=True,
            comment="TenantId — SAAS Phase 1, S2",
        ),
        sa.Column(
            "user_id",
            sa.String(36),
            sa.ForeignKey("user_accounts.id", ondelete="CASCADE"),
            nullable=False,
            index=True,
        ),
        sa.Column(
            "word_id",
            sa.String(36),
            sa.ForeignKey("vocabulary_words.id", ondelete="CASCADE"),
            nullable=False,
            index=True,
        ),
        sa.Column("quality", sa.String(20), nullable=False, comment="'again' | 'hard' | 'good' | 'easy'"),
        sa.Column("reviewed_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
        if_not_exists=True,
    )
    op.create_index(
        "ix_vocabulary_reviews_user_date",
        "vocabulary_reviews",
        ["user_id", sa.text("reviewed_at DESC")],
        if_not_exists=True,
    )


def downgrade() -> None:
    op.drop_index("ix_vocabulary_reviews_user_date", table_name="vocabulary_reviews", if_exists=True)
    op.drop_table("vocabulary_reviews")
    op.drop_index("ix_vocabulary_words_user_status", table_name="vocabulary_words", if_exists=True)
    op.drop_index("ix_vocabulary_words_user_next_review", table_name="vocabulary_words", if_exists=True)
    op.drop_table("vocabulary_words")
