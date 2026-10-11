"""Create billing_events table — P1-2 idempotent webhook fulfilment ledger.

Every processed PSP webhook event is recorded with a unique
(provider, provider_event_id); a replayed webhook is rejected by the
unique constraint so subscriptions are fulfilled exactly once.
"""

from __future__ import annotations

import logging
from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

logger = logging.getLogger("alembic.migration.0040")

revision: str = "0040"
down_revision: str | None = "0039"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.create_table(
        "billing_events",
        sa.Column("id", sa.String(length=36), primary_key=True),
        sa.Column(
            "tenant_id",
            sa.String(length=36),
            sa.ForeignKey("tenants.id", ondelete="CASCADE"),
            nullable=False,
        ),
        sa.Column("provider", sa.String(length=20), nullable=False),
        sa.Column("provider_event_id", sa.String(length=255), nullable=False),
        sa.Column("event_type", sa.String(length=64), nullable=False),
        sa.Column("tier", sa.String(length=20), nullable=False),
        sa.Column("amount_cents", sa.Integer(), server_default="0", nullable=False),
        sa.Column("currency", sa.String(length=3), server_default="usd", nullable=False),
        sa.Column("status", sa.String(length=20), server_default="processed", nullable=False),
        sa.Column("raw", sa.dialects.postgresql.JSONB().with_variant(sa.Text(), "sqlite"), server_default="{}"),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            server_default=sa.func.now(),
            nullable=False,
        ),
        sa.UniqueConstraint("provider", "provider_event_id", name="uq_billing_events_provider_event"),
        comment="PSP webhook event ledger for idempotent billing fulfilment",
    )
    op.create_index("ix_billing_events_tenant_id", "billing_events", ["tenant_id"])
    logger.info("[0040] billing_events table created.")


def downgrade() -> None:
    op.drop_table("billing_events")
