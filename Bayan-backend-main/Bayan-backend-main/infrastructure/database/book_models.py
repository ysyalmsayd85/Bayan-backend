"""SQLAlchemy ORM models for books, categories, and book_requests.

Maps directly to the legacy DB schema (``books``, ``categories``,
``book_requests`` tables) with correct column types matching the
actual PostgreSQL schema:

  - ``books.id``           → SERIAL (int PK)
  - ``categories.id``      → SERIAL (int PK)
  - ``book_requests.id``   → TEXT   (UUID string PK)
  - ``book_requests.book_id`` → INTEGER (FK to books.id)

See ``infrastructure/database/models.py`` for the *legacy* models that
are kept for backward-compatible imports during the migration window.
"""

from __future__ import annotations

from datetime import datetime

from sqlalchemy import (
    Boolean,
    DateTime,
    Float,
    ForeignKey,
    Index,
    Integer,
    String,
    Text,
    UniqueConstraint,
    func,
    text,
)
from sqlalchemy.dialects.postgresql import ARRAY, TSVECTOR
from sqlalchemy.orm import Mapped, mapped_column

from infrastructure.database.models import Base


class CategoryModel(Base):
    __tablename__ = "categories"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    name: Mapped[str] = mapped_column(Text, nullable=False)
    parent_id: Mapped[int | None] = mapped_column(
        Integer, ForeignKey("categories.id", ondelete="CASCADE"), nullable=True
    )
    tenant_id: Mapped[str] = mapped_column(
        String(36),
        default="00000000000000000000000000000000",
        server_default=text("'00000000000000000000000000000000'"),
        index=True,
    )
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        server_default=func.now(),
        onupdate=func.now(),
        nullable=False,
    )

    __table_args__ = (Index("idx_categories_parent_id", "parent_id"),)

    def __repr__(self) -> str:
        return f"<CategoryModel id={self.id} name={self.name!r}>"


class AuthorModel(Base):
    """Normalized author row (F3 — dedicated Author entity)."""

    __tablename__ = "authors"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    name: Mapped[str] = mapped_column(Text, nullable=False)
    name_normalized: Mapped[str] = mapped_column(Text, nullable=False)
    bio: Mapped[str | None] = mapped_column(Text)
    tenant_id: Mapped[str] = mapped_column(
        String(36),
        default="00000000000000000000000000000000",
        server_default=text("'00000000000000000000000000000000'"),
        index=True,
    )
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        server_default=func.now(),
        nullable=False,
    )

    __table_args__ = (
        Index("ix_authors_name_trgm", text("name gin_trgm_ops"), postgresql_using="gin"),
        UniqueConstraint("tenant_id", "name_normalized", name="uq_authors_tenant_name_normalized"),
    )

    def __repr__(self) -> str:
        return f"<AuthorModel id={self.id} name={self.name!r}>"


class BookModel(Base):
    __tablename__ = "books"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    title: Mapped[str] = mapped_column(Text, nullable=False)
    author: Mapped[str | None] = mapped_column(Text)
    author_id: Mapped[int | None] = mapped_column(
        Integer,
        ForeignKey("authors.id", ondelete="SET NULL"),
        nullable=True,
        index=True,
    )
    description: Mapped[str | None] = mapped_column(Text)
    category_id: Mapped[int | None] = mapped_column(
        Integer, ForeignKey("categories.id", ondelete="SET NULL"), nullable=True
    )

    file_url: Mapped[str | None] = mapped_column(Text)
    cover_url: Mapped[str | None] = mapped_column(Text, nullable=True)
    file_id: Mapped[str | None] = mapped_column(Text)
    file_unique_id: Mapped[str | None] = mapped_column(Text)
    file_size: Mapped[float | None] = mapped_column(Float)
    tags: Mapped[str | None] = mapped_column(Text)

    added_date: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        server_default=text("CURRENT_TIMESTAMP"),
    )

    book_hash: Mapped[str | None] = mapped_column(Text, unique=True, nullable=True)
    work_key: Mapped[str | None] = mapped_column(Text)
    source_url: Mapped[str | None] = mapped_column(Text)

    views: Mapped[int] = mapped_column(Integer, server_default=text("0"))
    downloads: Mapped[int] = mapped_column(Integer, server_default=text("0"))
    pub_year: Mapped[int | None] = mapped_column(Integer)

    # ── Rating denormalization (Stage 5.8) ──────────────
    # Cached aggregates over published reviews; maintained atomically by the
    # create/delete review use cases instead of running AVG() per book query.
    average_rating: Mapped[float] = mapped_column(Float, server_default=text("0"), nullable=False)
    review_count: Mapped[int] = mapped_column(Integer, server_default=text("0"), nullable=False)

    # ── License & access (Phase 7.1) ───────────────────────
    license_type: Mapped[str | None] = mapped_column(String(50), nullable=True)
    license_url: Mapped[str | None] = mapped_column(Text, nullable=True)
    provenance_source: Mapped[str | None] = mapped_column(String(100), nullable=True)
    access_type: Mapped[str] = mapped_column(
        String(20),
        server_default=text("'open'"),
        nullable=False,
    )
    submitted_by: Mapped[str | None] = mapped_column(
        String(36),
        ForeignKey("user_accounts.id", ondelete="SET NULL"),
        nullable=True,
    )

    search_vector: Mapped[str | None] = mapped_column(TSVECTOR, nullable=True)

    tenant_id: Mapped[str] = mapped_column(
        String(36),
        default="00000000000000000000000000000000",
        server_default=text("'00000000000000000000000000000000'"),
        index=True,
    )

    __table_args__ = (
        Index("ix_books_tenant_id_added_date", "tenant_id", text("added_date")),
        Index("idx_books_title_trgm", text("title gin_trgm_ops"), postgresql_using="gin"),
    )

    def __repr__(self) -> str:
        return f"<BookModel id={self.id} title={self.title!r} book_hash={self.book_hash!r}>"


class BookRequestModel(Base):
    __tablename__ = "book_requests"

    id: Mapped[str] = mapped_column(String(36), primary_key=True)
    user_id: Mapped[str] = mapped_column(
        String(36),
        ForeignKey("user_accounts.id", ondelete="CASCADE"),
        index=True,
        nullable=False,
    )
    book_id: Mapped[int | None] = mapped_column(Integer, ForeignKey("books.id", ondelete="CASCADE"), nullable=True)
    status: Mapped[str] = mapped_column(String(50), default="pending")
    requested_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        server_default=text("CURRENT_TIMESTAMP"),
    )
    tenant_id: Mapped[str] = mapped_column(
        String(36),
        default="00000000000000000000000000000000",
        server_default=text("'00000000000000000000000000000000'"),
        index=True,
    )

    # D7 free-form metadata
    title: Mapped[str] = mapped_column(Text, default="", server_default=text("''"))
    author: Mapped[str] = mapped_column(Text, default="", server_default=text("''"))
    notes: Mapped[str] = mapped_column(Text, default="", server_default=text("''"))

    __table_args__ = (
        Index("idx_book_requests_book_id", "book_id"),
        UniqueConstraint("user_id", "book_id", name="uq_book_request_user_book"),
    )

    def __repr__(self) -> str:
        return (
            f"<BookRequestModel id={self.id!r} user_id={self.user_id!r}"
            f" book_id={self.book_id} status={self.status!r} title={self.title!r}>"
        )


class DiscoverSeasonalModel(Base):
    __tablename__ = "discover_seasonal"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    title: Mapped[str] = mapped_column(String(255), nullable=False)
    description: Mapped[str] = mapped_column(Text, server_default="")
    year: Mapped[int] = mapped_column(Integer, nullable=False)
    month: Mapped[int | None] = mapped_column(Integer, nullable=True)
    book_ids: Mapped[list | None] = mapped_column(ARRAY(Integer), server_default=text("'{}'"))
    is_active: Mapped[bool] = mapped_column(Boolean, server_default=text("true"), nullable=False)
    sort_order: Mapped[int] = mapped_column(Integer, server_default=text("0"), nullable=False)
    created_at: Mapped[datetime] = mapped_column(
        DateTime,
        server_default=func.now(),
        nullable=False,
    )
    updated_at: Mapped[datetime] = mapped_column(
        DateTime,
        server_default=func.now(),
        onupdate=func.now(),
        nullable=False,
    )
    tenant_id: Mapped[str] = mapped_column(
        String(36),
        ForeignKey("tenants.id"),
        default="00000000000000000000000000000000",
        server_default=text("'00000000000000000000000000000000'"),
        index=True,
    )

    __table_args__ = (
        # book_ids is a documented non-relational array; GIN enables lookups (6.5).
        Index("ix_discover_seasonal_book_ids_gin", "book_ids", postgresql_using="gin"),
    )

    def __repr__(self) -> str:
        return f"<DiscoverSeasonalModel id={self.id} title={self.title!r} year={self.year}>"
