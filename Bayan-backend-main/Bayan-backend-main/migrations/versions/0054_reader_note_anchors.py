"""Add reader_note_anchors table for highlight anchor persistence (Stage 5.15).

Anchors (paragraph_index + character offsets) were stored only in the
device-local ``localStorage`` cache, so a note created with a highlight on one
device did not travel to other devices. A note may carry at most one anchor;
``note_id`` is the primary key and cascades with the owning note row, so
deleting a note removes its anchor in the same statement.

Revision ID: 0054
Revises: 0053
Create Date: 2026-09-12
"""

from __future__ import annotations

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "0054"
down_revision: str | None = "0053"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.create_table(
        "reader_note_anchors",
        sa.Column(
            "note_id",
            sa.String(36),
            sa.ForeignKey("reader_notes.id", ondelete="CASCADE"),
            primary_key=True,
            comment="Owning reader_note id (1:1)",
        ),
        sa.Column("paragraph_index", sa.Integer(), nullable=False),
        sa.Column("start_offset", sa.Integer(), nullable=False),
        sa.Column("end_offset", sa.Integer(), nullable=False),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            server_default=sa.func.now(),
            nullable=False,
        ),
        sa.Column(
            "updated_at",
            sa.DateTime(timezone=True),
            server_default=sa.func.now(),
            nullable=False,
        ),
        if_not_exists=True,
    )


def downgrade() -> None:
    try:
        op.drop_table("reader_note_anchors")
    except Exception:
        pass
