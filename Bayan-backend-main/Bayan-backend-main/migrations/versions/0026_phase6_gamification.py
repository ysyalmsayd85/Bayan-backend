"""Phase 6.1 — Gamification backend.

user_gamification: per-user streak + points state.
daily_checkins: one row per day a user checked in.
achievements: catalog of possible achievements.
user_achievements: join table — which achievements each user earned.
"""

from __future__ import annotations

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "0026"
down_revision: str | None = "0025"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.create_table(
        "user_gamification",
        sa.Column(
            "user_id",
            sa.String(36),
            sa.ForeignKey("user_accounts.id", ondelete="CASCADE"),
            primary_key=True,
        ),
        sa.Column("current_streak", sa.Integer(), server_default=sa.text("0"), nullable=False),
        sa.Column("longest_streak", sa.Integer(), server_default=sa.text("0"), nullable=False),
        sa.Column("total_points", sa.Integer(), server_default=sa.text("0"), nullable=False),
        sa.Column("last_active_date", sa.Date(), nullable=True),
        sa.Column(
            "created_at",
            sa.DateTime(),
            server_default=sa.func.now(),
            nullable=False,
        ),
        sa.Column(
            "updated_at",
            sa.DateTime(),
            server_default=sa.func.now(),
            nullable=False,
        ),
        if_not_exists=True,
    )

    op.create_table(
        "daily_checkins",
        sa.Column("id", sa.String(36), primary_key=True, comment="UUID-4 hex"),
        sa.Column(
            "user_id",
            sa.String(36),
            sa.ForeignKey("user_accounts.id", ondelete="CASCADE"),
            nullable=False,
            index=True,
        ),
        sa.Column("checkin_date", sa.Date(), nullable=False),
        sa.Column("points_earned", sa.Integer(), server_default=sa.text("10"), nullable=False),
        sa.Column(
            "created_at",
            sa.DateTime(),
            server_default=sa.func.now(),
            nullable=False,
        ),
        sa.UniqueConstraint("user_id", "checkin_date", name="uq_daily_checkins_user_date"),
        if_not_exists=True,
    )

    op.create_table(
        "achievements",
        sa.Column("id", sa.String(36), primary_key=True, comment="UUID-4 hex"),
        sa.Column("key", sa.String(50), nullable=False, unique=True),
        sa.Column("title", sa.String(255), nullable=False),
        sa.Column("description", sa.Text(), server_default="", nullable=False),
        sa.Column("icon", sa.String(100), nullable=True),
        sa.Column("points", sa.Integer(), server_default=sa.text("100"), nullable=False),
        sa.Column(
            "created_at",
            sa.DateTime(),
            server_default=sa.func.now(),
            nullable=False,
        ),
        if_not_exists=True,
    )

    op.create_table(
        "user_achievements",
        sa.Column(
            "user_id",
            sa.String(36),
            sa.ForeignKey("user_accounts.id", ondelete="CASCADE"),
            primary_key=True,
        ),
        sa.Column(
            "achievement_id",
            sa.String(36),
            sa.ForeignKey("achievements.id", ondelete="CASCADE"),
            primary_key=True,
        ),
        sa.Column(
            "earned_at",
            sa.DateTime(),
            server_default=sa.func.now(),
            nullable=False,
        ),
        if_not_exists=True,
    )

    # Seed default achievements (idempotent — skip rows that already exist)
    op.execute(
        sa.text(
            """
            INSERT INTO achievements (id, key, title, description, icon, points)
            VALUES
                ('00000000000000000000000000000001', 'first_checkin', 'First Steps', 'Completed your first daily check-in', 'star', 50),
                ('00000000000000000000000000000002', 'streak_3', 'On a Roll', 'Maintained a 3-day reading streak', 'flame', 100),
                ('00000000000000000000000000000003', 'streak_7', 'Week Warrior', 'Maintained a 7-day reading streak', 'flame', 250),
                ('00000000000000000000000000000004', 'streak_14', 'Two-Week Champion', 'Maintained a 14-day reading streak', 'trophy', 500),
                ('00000000000000000000000000000005', 'streak_30', 'Monthly Master', 'Maintained a 30-day reading streak', 'crown', 1000),
                ('00000000000000000000000000000006', 'streak_60', 'Dedication Diamond', 'Maintained a 60-day reading streak', 'diamond', 2500),
                ('00000000000000000000000000000007', 'streak_100', 'Century Club', 'Maintained a 100-day reading streak', 'crown', 5000)
            ON CONFLICT (id) DO NOTHING
            """
        )
    )


def downgrade() -> None:
    op.drop_table("user_achievements")
    op.drop_table("achievements")
    op.drop_table("daily_checkins")
    op.drop_table("user_gamification")
