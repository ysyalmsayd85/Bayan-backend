"""SQLAlchemy adapter for the AuthorRepo application port.

infrastructure/adapters/sqlalchemy_author_repo.py
─────────────────────────────────────────────────────────────────────
Implements lookups, on-demand creation, and count-based browsing for the
``authors`` table (F3 — dedicated Author entity).

Book authorship links are keyed on ``authors.name_normalized`` (the trimmed
author name) so repeated ingestions of the same writer never fan out into
duplicate rows.  The ``books.author_id`` back-reference is maintained by
``SqlalchemyBookRepo`` during book writes; this adapter only reads it (and
provisions rows on demand via :meth:`get_or_create`).

Multi-tenancy mirrors ``SqlalchemyBookRepo``: when ``TenantContext`` holds a
tenant id, queries are scoped to that tenant.
"""

from __future__ import annotations

import logging

from sqlalchemy import func, select, text
from sqlalchemy.exc import SQLAlchemyError
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from application.ports.repositories.author_repo import AuthorRepo, AuthorWithCount
from domain.entities.author import Author
from infrastructure.database.book_models import AuthorModel, BookModel
from shared.errors import AppError
from shared.ids import AuthorId, TenantId, mk_author_id
from shared.pagination import Page, Paginated
from shared.result import Err as ErrResult
from shared.result import Ok as OkResult
from shared.result import Result
from shared.tenant_context import TenantContext

__all__ = ["SqlalchemyAuthorRepo"]

logger = logging.getLogger(__name__)


def _normalize_name(name: str) -> str:
    """Trim the author name into the dedup key."""
    return name.strip()


def _model_to_author(model: AuthorModel) -> Author:
    return Author(
        tenant_id=TenantId(model.tenant_id),
        id=mk_author_id(int(model.id)),
        name=model.name,
        bio=model.bio,
        created_at=model.created_at,
    )


class SqlalchemyAuthorRepo(AuthorRepo):
    """SQLAlchemy implementation of the ``AuthorRepo`` application port."""

    def __init__(self, session_factory: async_sessionmaker[AsyncSession]) -> None:
        self._session_factory = session_factory

    async def get_or_create(self, *, name: str, tenant_id: TenantId) -> Result[Author, AppError]:
        normalized = _normalize_name(name)
        if not normalized:
            return ErrResult(AppError.INVALID_INPUT)
        tenant_str = str(tenant_id)
        try:
            async with self._session_factory() as session:
                # Try an existing row first (common path — no write traffic).
                stmt = select(AuthorModel).where(
                    AuthorModel.tenant_id == tenant_str,
                    AuthorModel.name_normalized == normalized,
                )
                result = await session.execute(stmt)
                model = result.scalar_one_or_none()

                if model is None:
                    await session.execute(
                        text(
                            "INSERT INTO authors (name, name_normalized, tenant_id) "
                            "VALUES (:name, :normalized, :tenant) "
                            "ON CONFLICT (tenant_id, name_normalized) DO NOTHING"
                        ).bindparams(name=normalized, normalized=str(normalized), tenant=tenant_str)
                    )
                    await session.commit()
                    result = await session.execute(stmt)
                    model = result.scalar_one_or_none()

                if model is None:
                    logger.error(
                        "[SqlalchemyAuthorRepo.get_or_create] race: author row missing after upsert name=%r",
                        normalized,
                    )
                    return ErrResult(AppError.INTERNAL)
            return OkResult(_model_to_author(model))
        except (SQLAlchemyError, ConnectionError, TimeoutError) as exc:
            logger.error("[SqlalchemyAuthorRepo.get_or_create] name=%r: %s", name, exc, exc_info=True)
            return ErrResult(AppError.UNAVAILABLE)

    async def get_by_id(self, author_id: AuthorId) -> Result[Author, AppError]:
        tenant_id = TenantContext.get()
        try:
            async with self._session_factory() as session:
                stmt = select(AuthorModel).where(AuthorModel.id == int(author_id))
                if tenant_id is not None:
                    stmt = stmt.where(AuthorModel.tenant_id == str(tenant_id))
                result = await session.execute(stmt)
                model = result.scalar_one_or_none()
            if model is None:
                return ErrResult(AppError.NOT_FOUND)
            return OkResult(_model_to_author(model))
        except (SQLAlchemyError, ConnectionError, TimeoutError) as exc:
            logger.error("[SqlalchemyAuthorRepo.get_by_id] aid=%d: %s", int(author_id), exc, exc_info=True)
            return ErrResult(AppError.UNAVAILABLE)

    async def list_with_counts(
        self,
        *,
        page: Page,
        search: str = "",
    ) -> Result[Paginated[AuthorWithCount], AppError]:
        tenant_id = TenantContext.get()
        trimmed = search.strip()
        pattern = f"%{trimmed}%"
        search_filter = AuthorModel.name.ilike(pattern) if trimmed else None
        try:
            async with self._session_factory() as session:
                base = (
                    select(
                        AuthorModel.id,
                        AuthorModel.name,
                        AuthorModel.name_normalized,
                        AuthorModel.bio,
                        AuthorModel.tenant_id,
                        AuthorModel.created_at,
                        func.count(BookModel.id).label("book_count"),
                    )
                    .outerjoin(
                        BookModel,
                        (BookModel.author_id == AuthorModel.id) & (BookModel.tenant_id == AuthorModel.tenant_id),
                    )
                    .where(*((search_filter,) if search_filter is not None else ()))
                )
                if tenant_id is not None:
                    base = base.where(AuthorModel.tenant_id == str(tenant_id))

                count_stmt = select(func.count()).select_from(AuthorModel)
                if search_filter is not None:
                    count_stmt = count_stmt.where(search_filter)
                if tenant_id is not None:
                    count_stmt = count_stmt.where(AuthorModel.tenant_id == str(tenant_id))

                total = int((await session.execute(count_stmt)).scalar_one())
                rows = (
                    await session.execute(
                        base.group_by(
                            AuthorModel.id,
                            AuthorModel.name,
                            AuthorModel.name_normalized,
                            AuthorModel.bio,
                            AuthorModel.tenant_id,
                            AuthorModel.created_at,
                        )
                        .order_by(func.count(BookModel.id).desc(), AuthorModel.name.asc(), AuthorModel.id.asc())
                        .limit(page.limit)
                        .offset(page.offset)
                    )
                ).all()
            items = [_row_to_author_with_count(r) for r in rows]
            return OkResult(Paginated(items=items, total=total, page=page))
        except (SQLAlchemyError, ConnectionError, TimeoutError) as exc:
            logger.error("[SqlalchemyAuthorRepo.list_with_counts] %s", exc, exc_info=True)
            return ErrResult(AppError.UNAVAILABLE)

    async def count_books(self, author_id: AuthorId) -> Result[int, AppError]:
        tenant_id = TenantContext.get()
        try:
            async with self._session_factory() as session:
                stmt = select(func.count(BookModel.id)).where(BookModel.author_id == int(author_id))
                if tenant_id is not None:
                    stmt = stmt.where(BookModel.tenant_id == str(tenant_id))
                total = int((await session.execute(stmt)).scalar_one())
            return OkResult(total)
        except (SQLAlchemyError, ConnectionError, TimeoutError) as exc:
            logger.error("[SqlalchemyAuthorRepo.count_books] aid=%d: %s", int(author_id), exc, exc_info=True)
            return ErrResult(AppError.UNAVAILABLE)


def _row_to_author_with_count(row: object) -> AuthorWithCount:
    id_, name, _, bio, tenant_id, created_at, book_count = (
        row.id,
        row.name,
        row.name_normalized,
        row.bio,
        row.tenant_id,
        row.created_at,
        row.book_count,
    )
    return _AuthorData(
        author=Author(
            tenant_id=TenantId(str(tenant_id)),
            id=mk_author_id(int(id_)),
            name=str(name),
            bio=bio if bio is not None else None,
            created_at=created_at,
        ),
        book_count=int(book_count or 0),
    )


class _AuthorData:
    """Lightweight ``AuthorWithCount`` implementation used by the adapter."""

    __slots__ = ("author", "book_count")

    def __init__(self, *, author: Author, book_count: int) -> None:
        self.author = author
        self.book_count = book_count
