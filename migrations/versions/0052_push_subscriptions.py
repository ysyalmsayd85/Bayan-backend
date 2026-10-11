"""Create push_subscriptions table (Stage 5.4 — Web Push notifications).

Stores browser Web Push subscriptions registered by readers via
``POST /users/me/notifications/push/subscribe``.  The composite unique on
``(user_id, endpoint)`` keeps re-subscribes idempotent.

Revision ID: 0052
Revises: 0051
Create Date: 2026-09-11
"""

from __future__ import annotations

import logging
from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

logger = logging.getLogger("alembic.migration.0052")

revision: str = "0052"
down_revision: str | None = "0051"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.create_table(
        "push_subscriptions",
        sa.Column("id", sa.String(36), primary_key=True, comment="UUID-4 hex (PushSubscriptionId)"),
        sa.Column(
            "tenant_id",
            sa.String(36),
            sa.ForeignKey("tenants.id"),
            nullable=False,
            server_default="00000000000000000000000000000000",
            comment="TenantId — SAAS Phase 1, S2",
        ),
        sa.Column(
            "user_id", sa.String(36), sa.ForeignKey("user_accounts.id", ondelete="CASCADE"), nullable=False, index=True
        ),
        sa.Column("endpoint", sa.String(500), nullable=False),
        sa.Column("p256dh", sa.String(300), nullable=False),
        sa.Column("auth", sa.String(300), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
        sa.UniqueConstraint("user_id", "endpoint", name="uq_push_subscriptions_user_endpoint"),
        if_not_exists=True,
    )
    logger.info("[0052] push_subscriptions table created.")


def downgrade() -> None:
    op.drop_table("push_subscriptions")
