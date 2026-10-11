"""SQLAlchemy ORM models for the billing subsystem (P1-2).

``billing_events`` is the DB-backed idempotency ledger: every processed
PSP webhook event is recorded with a unique ``(provider, provider_event_id)``
so replayed webhooks are silently fulfilled exactly once.
"""

from __future__ import annotations

from datetime import UTC, datetime

import sqlalchemy as sa
from sqlalchemy import DateTime, Integer, String, func
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.orm import Mapped, mapped_column

from infrastructure.database.models import Base


class BillingEventModel(Base):
    """A single processed PSP webhook / payment event (idempotency ledger)."""

    __tablename__ = "billing_events"

    id: Mapped[str] = mapped_column(String(36), primary_key=True)
    tenant_id: Mapped[str] = mapped_column(
        String(36),
        sa.ForeignKey("tenants.id", ondelete="CASCADE"),
        nullable=False,
        index=True,
    )
    provider: Mapped[str] = mapped_column(String(20), nullable=False)
    provider_event_id: Mapped[str] = mapped_column(String(255), nullable=False)
    event_type: Mapped[str] = mapped_column(String(64), nullable=False)
    tier: Mapped[str] = mapped_column(String(20), nullable=False)
    amount_cents: Mapped[int] = mapped_column(Integer, default=0, server_default="0", nullable=False)
    currency: Mapped[str] = mapped_column(String(3), default="usd", server_default="usd", nullable=False)
    status: Mapped[str] = mapped_column(
        String(20),
        default="processed",
        server_default="processed",
        nullable=False,
    )
    raw: Mapped[dict] = mapped_column(JSONB, default=dict, server_default="{}")
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        default=lambda: datetime.now(tz=UTC),
        server_default=func.now(),
        nullable=False,
    )
    __table_args__ = (
        sa.UniqueConstraint("provider", "provider_event_id", name="uq_billing_events_provider_event"),
        sa.Index("ix_billing_events_tenant_id_created_at", "tenant_id", sa.text("created_at DESC")),
    )

    def __repr__(self) -> str:
        return (
            f"<BillingEventModel provider={self.provider!r} event={self.provider_event_id!r} type={self.event_type!r}>"
        )
