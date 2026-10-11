"""Create discover_seasonal table + seed default seasonal content.

Phase 2.6 — Discover HTTP API.
discover_seasonal stores configurable seasonal/featured sections
for the discover feed (e.g. "Book of the Month", "Summer Reads").
Seeded with default content; no admin UI in this phase.
"""

from __future__ import annotations

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "0015"
down_revision: str | None = "0014"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.create_table(
        "discover_seasonal",
        sa.Column("id", sa.Integer(), primary_key=True, autoincrement=True),
        sa.Column("title", sa.String(255), nullable=False, comment="Section heading (e.g. 'اختر الشهر')"),
        sa.Column("description", sa.Text(), server_default=""),
        sa.Column("year", sa.Integer(), nullable=False, comment="Calendar year this entry targets"),
        sa.Column("month", sa.Integer(), nullable=True, comment="1-12; NULL means evergreen"),
        sa.Column("book_ids", sa.ARRAY(sa.Integer()), server_default="{}", comment="Ordered list of book PKs"),
        sa.Column("is_active", sa.Boolean(), server_default=sa.text("true"), nullable=False),
        sa.Column("sort_order", sa.Integer(), server_default=sa.text("0"), nullable=False),
        sa.Column("created_at", sa.DateTime(), server_default=sa.func.now(), nullable=False),
        sa.Column("updated_at", sa.DateTime(), server_default=sa.func.now(), onupdate=sa.func.now(), nullable=False),
        if_not_exists=True,
    )

    current_year = "EXTRACT(YEAR FROM CURRENT_DATE)"
    current_month = "EXTRACT(MONTH FROM CURRENT_DATE)"
    op.execute(
        f"""
        INSERT INTO discover_seasonal (title, description, year, month, book_ids, sort_order)
        SELECT t.title, t.description, t.year, t.month, t.book_ids, t.sort_order
        FROM (VALUES
            ('اختر الشهر', 'أفضل كتاب تم اختياره لهذا الشهر',
             {current_year}, {current_month}, '{{}}'::integer[], 1),
            ('الأكثر مبيعاً', 'الكتب الأكثر مبيعاً هذا الموسم',
             {current_year}, NULL, '{{}}'::integer[], 2),
            ('توصيات المحرر', 'اختيارات فريق التحرير',
             {current_year}, NULL, '{{}}'::integer[], 3)
        ) AS t(title, description, year, month, book_ids, sort_order)
        WHERE NOT EXISTS (SELECT 1 FROM discover_seasonal);
        """
    )


def downgrade() -> None:
    op.drop_table("discover_seasonal")
