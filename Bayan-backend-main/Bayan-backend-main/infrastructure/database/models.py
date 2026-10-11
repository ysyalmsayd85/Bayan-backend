"""SQLAlchemy ORM Base + UserModel — Bayan Core System.

S8 MIGRATION COMPLETE
─────────────────────
The ``Base`` declarative base class is shared by every ORM model in the
codebase (auth_models, book_models, orm_models, tenant_models,
api_key_models).  Only ``UserModel`` remains here for backward-compatible
imports during the migration window.

Legacy models that duplicated ``book_models.py`` (CategoryModel, BookModel,
BookRequestModel, AuditLogModel) have been removed to prevent SQLAlchemy
table-name conflicts.  New consumers should import from
``infrastructure.database.orm_models`` or the dedicated model modules.
"""

from __future__ import annotations

from datetime import UTC, datetime

from sqlalchemy import BigInteger, DateTime, String
from sqlalchemy.orm import DeclarativeBase, Mapped, mapped_column


class Base(DeclarativeBase):
    """Declarative base class for all SQLAlchemy models."""

    pass


class UserModel(Base):
    """DEPRECATED — Legacy Telegram-linked user table.

    Use ``user_accounts`` (UUID-based) instead.
    Retained as a fallback by ``identity_resolver_adapter``; will be
    removed once all identity resolution uses the new auth tables.
    """

    __tablename__ = "users"

    id: Mapped[str] = mapped_column(String(36), primary_key=True)
    telegram_id: Mapped[int] = mapped_column(BigInteger, unique=True, index=True)
    username: Mapped[str | None] = mapped_column(String(255))
    full_name: Mapped[str | None] = mapped_column(String(255))
    role: Mapped[str] = mapped_column(String(50), default="user")
    tenant_id: Mapped[str] = mapped_column(String(36), default="00000000000000000000000000000000")
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), default=lambda: datetime.now(tz=UTC), nullable=False
    )
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        default=lambda: datetime.now(tz=UTC),
        onupdate=lambda: datetime.now(tz=UTC),
        nullable=False,
    )

    def __repr__(self) -> str:
        return f"<UserModel id={self.id!r} telegram_id={self.telegram_id} role={self.role!r}>"
