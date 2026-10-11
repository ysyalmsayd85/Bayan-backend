"""SQLAlchemy ORM model for the Tenant aggregate.

SAAS TRANSFORMATION — Phase 1, S1

Managed exclusively by Alembic.  The ``tenants`` table lives in the
``public`` schema and is the root of all multi-tenant data isolation.
"""

from __future__ import annotations

from datetime import UTC, datetime

from sqlalchemy import DateTime, String, func
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.orm import Mapped, mapped_column

from infrastructure.database.models import Base


class TenantModel(Base):
    """A tenant organisation in the multi-tenant system.

    Maps to :class:`domain.entities.tenant.Tenant`.
    """

    __tablename__ = "tenants"

    id: Mapped[str] = mapped_column(
        String(36),
        primary_key=True,
        comment="UUID-4 hex (TenantId)",
    )
    name: Mapped[str] = mapped_column(
        String(255),
        nullable=False,
        comment="Organisation display name",
    )
    slug: Mapped[str] = mapped_column(
        String(100),
        unique=True,
        nullable=False,
        index=True,
        comment="Unique URL-safe identifier used for schema namespacing",
    )
    tier: Mapped[str] = mapped_column(
        String(20),
        default="free",
        server_default="free",
        comment="FREE | BASIC | PRO | ENTERPRISE",
    )
    status: Mapped[str] = mapped_column(
        String(20),
        default="active",
        server_default="active",
        comment="ACTIVE | SUSPENDED | TRIAL_EXPIRED",
    )
    settings: Mapped[dict | None] = mapped_column(
        JSONB,
        default=dict,
        server_default="{}",
        comment="White-label config, feature flags, etc.",
    )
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

    def __repr__(self) -> str:
        return f"<TenantModel id={self.id!r} slug={self.slug!r} tier={self.tier!r}>"
