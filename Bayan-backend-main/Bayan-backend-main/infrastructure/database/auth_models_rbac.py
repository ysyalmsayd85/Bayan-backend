"""infrastructure/database/auth_models_rbac.py.

SQLAlchemy ORM models for RBAC (roles, permissions) and personal library
(saved books, collections, recently viewed).

Extracted from auth_models.py (660-line god object) in Stage 2.3.
"""

from __future__ import annotations

from datetime import UTC, datetime
from typing import Any

from sqlalchemy import (
    Boolean,
    DateTime,
    ForeignKey,
    Index,
    Integer,
    String,
    Text,
    UniqueConstraint,
    func,
    text,
)
from sqlalchemy.orm import Mapped, mapped_column, relationship

from infrastructure.database.models import Base


class RoleModel(Base):
    """An RBAC role bundling a set of permissions.

    Maps to :class:`domain.entities.role.Role`.
    System roles (``is_system_role=True``) cannot be deleted by admin users.
    """

    __tablename__ = "roles"

    id: Mapped[int] = mapped_column(
        Integer,
        primary_key=True,
        autoincrement=True,
    )
    tenant_id: Mapped[str] = mapped_column(
        String(36),
        ForeignKey("tenants.id"),
        default="00000000000000000000000000000000",
        server_default="00000000000000000000000000000000",
        index=True,
        comment="TenantId — SAAS Phase 1, S2",
    )
    name: Mapped[str] = mapped_column(
        String(100),
        nullable=False,
        comment="Display name, e.g. 'Super Admin'",
    )
    slug: Mapped[str] = mapped_column(
        String(100),
        nullable=False,
        comment="Unique per-tenant code identifier, e.g. 'super_admin'",
    )
    description: Mapped[str] = mapped_column(
        Text,
        default="",
        server_default="",
    )
    is_system_role: Mapped[bool] = mapped_column(
        Boolean,
        default=False,
        server_default="false",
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

    __table_args__ = (
        # F-13: slug uniqueness is scoped per tenant, never global.
        UniqueConstraint("tenant_id", "slug", name="uq_roles_tenant_slug"),
    )

    permissions: Mapped[list[PermissionModel]] = relationship(
        "PermissionModel",
        secondary="role_permissions",
        back_populates="roles",
    )
    users: Mapped[list[Any]] = relationship(
        "UserAccountModel",
        secondary="user_roles",
        back_populates="roles",
    )

    def __repr__(self) -> str:
        return f"<RoleModel id={self.id} slug={self.slug!r}>"


class PermissionModel(Base):
    """A fine-grained permission code.

    Maps to ``domain.value_objects.permissions.Permission`` enum.
    """

    __tablename__ = "permissions"

    id: Mapped[int] = mapped_column(
        Integer,
        primary_key=True,
        autoincrement=True,
    )
    tenant_id: Mapped[str] = mapped_column(
        String(36),
        ForeignKey("tenants.id"),
        default="00000000000000000000000000000000",
        server_default="00000000000000000000000000000000",
        nullable=False,
        index=True,
        comment="TenantId — SAAS Phase 1, S2",
    )
    code: Mapped[str] = mapped_column(
        String(100),
        nullable=False,
        index=True,
        comment="e.g. 'book.upload', 'user.manage'",
    )
    description: Mapped[str] = mapped_column(
        Text,
        default="",
        server_default="",
    )

    __table_args__ = (UniqueConstraint("tenant_id", "code", name="uq_permissions_tenant_code"),)

    roles: Mapped[list[RoleModel]] = relationship(
        "RoleModel",
        secondary="role_permissions",
        back_populates="permissions",
    )

    def __repr__(self) -> str:
        return f"<PermissionModel id={self.id} code={self.code!r}>"


class RolePermissionModel(Base):
    """Many-to-many join: role → permission."""

    __tablename__ = "role_permissions"

    role_id: Mapped[int] = mapped_column(
        Integer,
        ForeignKey("roles.id", ondelete="CASCADE"),
        primary_key=True,
    )
    tenant_id: Mapped[str] = mapped_column(
        String(36),
        ForeignKey("tenants.id"),
        default="00000000000000000000000000000000",
        server_default="00000000000000000000000000000000",
        nullable=False,
        index=True,
        comment="TenantId — SAAS Phase 1, S2",
    )
    permission_id: Mapped[int] = mapped_column(
        Integer,
        ForeignKey("permissions.id", ondelete="CASCADE"),
        primary_key=True,
    )
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        default=lambda: datetime.now(tz=UTC),
        server_default=func.now(),
        onupdate=lambda: datetime.now(tz=UTC),
        nullable=False,
    )


class UserRoleModel(Base):
    """Many-to-many join: user → role."""

    __tablename__ = "user_roles"

    user_id: Mapped[str] = mapped_column(
        String(36),
        ForeignKey("user_accounts.id", ondelete="CASCADE"),
        primary_key=True,
    )
    tenant_id: Mapped[str] = mapped_column(
        String(36),
        ForeignKey("tenants.id"),
        default="00000000000000000000000000000000",
        server_default="00000000000000000000000000000000",
        nullable=False,
        index=True,
        comment="TenantId — SAAS Phase 1, S2",
    )
    role_id: Mapped[int] = mapped_column(
        Integer,
        ForeignKey("roles.id", ondelete="CASCADE"),
        primary_key=True,
    )
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        default=lambda: datetime.now(tz=UTC),
        server_default=func.now(),
        onupdate=lambda: datetime.now(tz=UTC),
        nullable=False,
    )


# ═══════════════════════════════════════════════════════════════════════════════
# 3.D — Personal library (Phase 2.2)
# ═══════════════════════════════════════════════════════════════════════════════


class SavedBookModel(Base):
    """A book saved/bookmarked by a user for quick access.

    Maps to ``domain.entities.saved_book.SavedBook``.
    Composite PK on (user_id, book_id).
    """

    __tablename__ = "saved_books"

    user_id: Mapped[str] = mapped_column(
        String(36),
        ForeignKey("user_accounts.id", ondelete="CASCADE"),
        primary_key=True,
    )
    book_id: Mapped[int] = mapped_column(
        Integer,
        ForeignKey("books.id", ondelete="CASCADE"),
        primary_key=True,
    )
    saved_at: Mapped[datetime] = mapped_column(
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

    user: Mapped[Any] = relationship(
        "UserAccountModel",
        back_populates="saved_books",
    )

    def __repr__(self) -> str:
        return f"<SavedBookModel user_id={self.user_id!r} book_id={self.book_id!r}>"


class CollectionModel(Base):
    """A user-created collection of books.

    Maps to ``domain.entities.collection.Collection``.
    """

    __tablename__ = "collections"

    id: Mapped[str] = mapped_column(
        String(36),
        primary_key=True,
        comment="UUID-4 hex (CollectionId)",
    )
    user_id: Mapped[str] = mapped_column(
        String(36),
        ForeignKey("user_accounts.id", ondelete="CASCADE"),
        nullable=False,
        index=True,
    )
    name: Mapped[str] = mapped_column(
        String(255),
        nullable=False,
    )
    description: Mapped[str] = mapped_column(
        Text,
        default="",
        server_default="",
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

    user: Mapped[Any] = relationship(
        "UserAccountModel",
        back_populates="collections",
    )

    books: Mapped[list[CollectionBookModel]] = relationship(
        "CollectionBookModel",
        back_populates="collection",
    )

    def __repr__(self) -> str:
        return f"<CollectionModel id={self.id!r} name={self.name!r}>"


class CollectionBookModel(Base):
    """Join table: which books belong to which collection."""

    __tablename__ = "collection_books"

    collection_id: Mapped[str] = mapped_column(
        String(36),
        ForeignKey("collections.id", ondelete="CASCADE"),
        primary_key=True,
    )
    book_id: Mapped[int] = mapped_column(
        Integer,
        ForeignKey("books.id", ondelete="CASCADE"),
        primary_key=True,
    )
    added_at: Mapped[datetime] = mapped_column(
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

    collection: Mapped[CollectionModel] = relationship(
        "CollectionModel",
        back_populates="books",
    )

    def __repr__(self) -> str:
        return f"<CollectionBookModel collection_id={self.collection_id!r} book_id={self.book_id!r}>"


class RecentlyViewModel(Base):
    """Tracks recently viewed books per user, capped at 50 entries."""

    __tablename__ = "recently_viewed"

    user_id: Mapped[str] = mapped_column(
        String(36),
        ForeignKey("user_accounts.id", ondelete="CASCADE"),
        primary_key=True,
    )
    book_id: Mapped[int] = mapped_column(
        Integer,
        ForeignKey("books.id", ondelete="CASCADE"),
        primary_key=True,
    )
    viewed_at: Mapped[datetime] = mapped_column(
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

    __table_args__ = (Index("ix_recently_viewed_user_id_viewed_at", "user_id", text("viewed_at DESC")),)

    user: Mapped[Any] = relationship(
        "UserAccountModel",
        back_populates="recently_viewed",
    )

    def __repr__(self) -> str:
        return f"<RecentlyViewModel user_id={self.user_id!r} book_id={self.book_id!r}>"
