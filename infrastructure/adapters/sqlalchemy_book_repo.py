"""SQLAlchemy adapter for the BookRepo application port.

Uses the correct ORM models from ``infrastructure/database/book_models.py``
with ``select()`` / ``text()`` hybrid.  The models now match the deployed
schema exactly (``books.id`` is auto-increment INTEGER).
"""

from __future__ import annotations

import asyncio
import logging
from datetime import UTC, datetime, timedelta
from typing import Any

from sqlalchemy import Interval, bindparam, delete, func, select, text, union_all
from sqlalchemy.exc import IntegrityError, SQLAlchemyError
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from application.dto.search_dto import SearchQueryDTO
from application.ports.repositories.book_repo import BookRepo
from domain.entities.book import Book
from infrastructure.database.book_models import AuthorModel, BookModel
from shared.constants import DEFAULT_TENANT_ID
from shared.errors import AppError
from shared.ids import BookId
from shared.ids import BookId as MkBookId
from shared.pagination import Page, Paginated
from shared.result import Err as ErrResult
from shared.result import Ok as OkResult
from shared.result import Result
from shared.tenant_context import TenantContext
from shared.time_utils import ensure_utc, to_naive_utc, utc_now

__all__ = ["SqlalchemyBookRepo"]

logger = logging.getLogger(__name__)


def _resolve_book_tenant_ids(tenant_id: str | None) -> tuple[str, ...] | None:
    """Resolve which tenant catalogs a caller may read.

    The shared public catalog lives under the all-zeros DEFAULT tenant and is
    exposed to every caller by the browse/search/discover routes.  Resolving a
    specific book from an authenticated tenant context must therefore match the
    caller's own tenant *and* the shared DEFAULT catalog, or a book that is
    listed in the catalog cannot be opened, downloaded, or saved.

    ``None`` (no tenant scope active) keeps the historical unscoped behaviour.
    """
    if tenant_id is None:
        return None
    if tenant_id == str(DEFAULT_TENANT_ID):
        return (str(DEFAULT_TENANT_ID),)
    return (str(tenant_id), str(DEFAULT_TENANT_ID))


def _book_tenant_filter() -> tuple[str, dict[str, str]]:
    """Build the tenant-scoping WHERE fragment for the raw search/browse SQL.

    Mirrors ``get_by_id`` (which filters with
    ``BookModel.tenant_id.in_(_resolve_book_tenant_ids(...))``) so a caller sees
    its own tenant *and* the shared DEFAULT catalog.  A strict
    ``tenant_id = :tenant_id`` comparison hid the shared catalog from every
    non-default tenant and hid that tenant's own books whenever the request
    resolved to DEFAULT, which is what made a SQL-visible seeded row return
    ``total: 0`` through ``GET /books/search`` (F-1 / F-P1-02).

    Returns an empty fragment when no tenant scope is active, preserving the
    historical unscoped behaviour.
    """
    tenant_id = TenantContext.get()
    if tenant_id is None:
        return "", {}
    tenant_ids = _resolve_book_tenant_ids(str(tenant_id))
    if tenant_ids is None:
        return "", {}
    placeholders = ", ".join(f":book_tenant_{i}" for i in range(len(tenant_ids)))
    params = {f"book_tenant_{i}": value for i, value in enumerate(tenant_ids)}
    return f"AND books.tenant_id IN ({placeholders})", params


# F9: Centralized set of columns used in raw-SQL queries.  A regression test
# (tests/unit/test_f9_raw_sql_orm_parity.py) asserts this set matches the
# columns defined on ``BookModel`` so schema drift is caught at test time.
_RAW_SQL_COLUMNS: frozenset[str] = frozenset(
    {
        "id",
        "title",
        "author",
        "author_id",
        "description",
        "category_id",
        "file_url",
        "cover_url",
        "file_id",
        "file_unique_id",
        "file_size",
        "tags",
        "added_date",
        "book_hash",
        "work_key",
        "source_url",
        "views",
        "downloads",
        "pub_year",
        "tenant_id",
        # license / access columns (Phase 7.1)
        "license_type",
        "license_url",
        "provenance_source",
        "access_type",
        "submitted_by",
        # rating denormalization (Stage 5.8)
        "average_rating",
        "review_count",
    }
)

_FTS_COUNT_SQL = """
    SELECT COUNT(*) AS total
    FROM books
    WHERE (file_url IS NOT NULL OR file_id IS NOT NULL)
      AND search_vector @@ plainto_tsquery('arabic_ext', :query)
      {category_filter}
      {language_filter}
      {year_filter}
      {tenant_filter}
"""

_FTS_SELECT_SQL = """
    SELECT
        id, title, author, description, category_id,
        file_url, file_id, file_unique_id, file_size, tags,
        added_date, book_hash, work_key, source_url,
        views, downloads, pub_year, tenant_id,
        average_rating, review_count
    FROM books
    WHERE (file_url IS NOT NULL OR file_id IS NOT NULL)
      AND search_vector @@ plainto_tsquery('arabic_ext', :query)
      {category_filter}
      {language_filter}
      {year_filter}
      {tenant_filter}
    {order_clause}
    LIMIT :limit_val OFFSET :offset_val
"""

_ILIKE_COUNT_SQL = """
    SELECT COUNT(*) AS total
    FROM books
    WHERE (file_url IS NOT NULL OR file_id IS NOT NULL)
      AND (title ILIKE :pattern OR author ILIKE :pattern OR tags ILIKE :pattern)
      {category_filter}
      {language_filter}
      {year_filter}
      {tenant_filter}
"""

_ILIKE_SELECT_SQL = """
    SELECT
        id, title, author, description, category_id,
        file_url, file_id, file_unique_id, file_size, tags,
        added_date, book_hash, work_key, source_url,
        views, downloads, pub_year, tenant_id,
        average_rating, review_count
    FROM books
    WHERE (file_url IS NOT NULL OR file_id IS NOT NULL)
      AND (title ILIKE :pattern OR author ILIKE :pattern OR tags ILIKE :pattern)
      {category_filter}
      {language_filter}
      {year_filter}
      {tenant_filter}
    {order_clause}
    LIMIT :limit_val OFFSET :offset_val
"""

_BROWSE_COUNT_SQL = """
    SELECT COUNT(*) AS total
    FROM books
    WHERE (file_url IS NOT NULL OR file_id IS NOT NULL)
      {category_filter}
      {language_filter}
      {year_filter}
      {tenant_filter}
"""

_BROWSE_SELECT_SQL = """
    SELECT
        id, title, author, description, category_id,
        file_url, file_id, file_unique_id, file_size, tags,
        added_date, book_hash, work_key, source_url,
        views, downloads, pub_year, tenant_id
    FROM books
    WHERE (file_url IS NOT NULL OR file_id IS NOT NULL)
      {category_filter}
      {language_filter}
      {year_filter}
      {tenant_filter}
    {order_clause}
    LIMIT :limit_val OFFSET :offset_val
"""

_INSERT_SQL = """
    INSERT INTO books (
        title, author, description, category_id,
        file_id, file_unique_id, file_size, tags,
        added_date, book_hash, work_key, source_url,
        views, downloads, pub_year, file_url, cover_url,
        author_id
        {tenant_column}
    )
    VALUES (
        :title, :author, :description, :category_id,
        :file_id, :file_unique_id, :file_size, :tags,
        :added_date, :book_hash, :work_key, :source_url,
        :views, :downloads, :pub_year, :file_url, :cover_url,
        :author_id
        {tenant_value}
    )
    ON CONFLICT (book_hash) DO NOTHING
    RETURNING id
"""

_GET_BY_AUTHOR_SQL = """
    SELECT
        id, title, author, description, category_id, author_id,
        file_url, cover_url, file_id, file_unique_id, file_size, tags,
        added_date, book_hash, work_key, source_url,
        views, downloads, pub_year, tenant_id
    FROM books
    WHERE author_id = :aid
      {tenant_filter}
    ORDER BY views DESC, id DESC
    LIMIT :limit_val OFFSET :offset_val
"""


def _row_to_book(row: Any) -> Book:
    file_size_bytes: float = float(row.file_size or 0.0)
    file_size_mb = round(file_size_bytes / 1_000_000, 6) if file_size_bytes else 0.0

    added_raw = row.added_date
    added_at = ensure_utc(added_raw) if added_raw is not None else utc_now()

    return Book(
        tenant_id=row.tenant_id,
        id=MkBookId(int(row.id)),
        title=row.title,
        author=row.author or "",
        author_id=getattr(row, "author_id", None),
        description=row.description or "",
        category_id=row.category_id,
        file_url=row.file_url,
        cover_url=getattr(row, "cover_url", None),
        file_id=row.file_id,
        file_unique_id=row.file_unique_id,
        file_size_mb=file_size_mb,
        tags=row.tags or "",
        added_at=added_at,
        book_hash=row.book_hash or "",
        work_key=row.work_key,
        source_url=row.source_url,
        views=int(row.views or 0),
        downloads=int(row.downloads or 0),
        pub_year=row.pub_year,
        average_rating=float(getattr(row, "average_rating", None) or 0.0),
        review_count=int(getattr(row, "review_count", None) or 0),
    )


def _book_to_params(book: Book) -> dict[str, Any]:
    file_size_bytes = round(book.file_size_mb * 1_000_000, 2)
    added_at = to_naive_utc(book.added_at) if isinstance(book.added_at, datetime) else to_naive_utc(datetime.now(UTC))
    return {
        "title": book.title,
        "author": book.author,
        "author_id": book.author_id,
        "description": book.description,
        "category_id": book.category_id,
        "file_id": book.file_id,
        "file_unique_id": book.file_unique_id,
        "file_size": file_size_bytes,
        "tags": book.tags,
        "added_date": added_at,
        "book_hash": book.book_hash,
        "work_key": book.work_key,
        "source_url": book.source_url,
        "views": book.views,
        "downloads": book.downloads,
        "pub_year": book.pub_year,
        "file_url": book.file_url,
        "cover_url": book.cover_url,
    }


def _order_clause(sort: str, *, use_fts: bool, query: str = "") -> str:
    """Return an ``ORDER BY`` SQL fragment for the given *sort* value."""
    sort = sort.lower()
    if sort == "relevance":
        if use_fts:
            return "ORDER BY ts_rank(search_vector, plainto_tsquery('arabic_ext', :query)) DESC, downloads DESC"
        return "ORDER BY downloads DESC, views DESC"
    if sort == "newest":
        return "ORDER BY added_date DESC, id DESC"
    if sort == "views":
        return "ORDER BY views DESC, id DESC"
    if sort == "downloads":
        return "ORDER BY downloads DESC, views DESC"
    return "ORDER BY downloads DESC, views DESC"


def _build_search_params(
    dto: SearchQueryDTO,
    *,
    use_fts: bool,
) -> tuple[str, str, dict[str, Any], dict[str, Any]]:
    cat_fragment = "AND category_id = :category_id" if dto.filter_category_id is not None else ""
    lang_fragment = "AND tags ILIKE :lang_pattern" if dto.filter_language is not None else ""
    year_fragment = ""
    if dto.filter_year_from is not None:
        year_fragment += " AND pub_year >= :year_from"
    if dto.filter_year_to is not None:
        year_fragment += " AND pub_year <= :year_to"
    tenant_fragment, tenant_params = _book_tenant_filter()

    page = dto.pagination
    order = _order_clause(dto.sort, use_fts=use_fts, query=dto.query)

    if use_fts:
        count_sql = _FTS_COUNT_SQL.format(
            category_filter=cat_fragment,
            language_filter=lang_fragment,
            year_filter=year_fragment,
            tenant_filter=tenant_fragment,
        )
        select_sql = _FTS_SELECT_SQL.format(
            category_filter=cat_fragment,
            language_filter=lang_fragment,
            year_filter=year_fragment,
            tenant_filter=tenant_fragment,
            order_clause=order,
        )
        count_params: dict[str, Any] = {"query": dto.query, **tenant_params}
        if dto.filter_category_id is not None:
            count_params["category_id"] = int(dto.filter_category_id)
        if dto.filter_language is not None:
            count_params["lang_pattern"] = f"%{dto.filter_language}%"
        if dto.filter_year_from is not None:
            count_params["year_from"] = dto.filter_year_from
        if dto.filter_year_to is not None:
            count_params["year_to"] = dto.filter_year_to
        select_params = {**count_params, "limit_val": page.limit, "offset_val": page.offset}
    else:
        pattern = f"%{dto.query}%"
        count_sql = _ILIKE_COUNT_SQL.format(
            category_filter=cat_fragment,
            language_filter=lang_fragment,
            year_filter=year_fragment,
            tenant_filter=tenant_fragment,
        )
        select_sql = _ILIKE_SELECT_SQL.format(
            category_filter=cat_fragment,
            language_filter=lang_fragment,
            year_filter=year_fragment,
            tenant_filter=tenant_fragment,
            order_clause=order,
        )
        count_params: dict[str, Any] = {"pattern": pattern, **tenant_params}
        if dto.filter_category_id is not None:
            count_params["category_id"] = int(dto.filter_category_id)
        if dto.filter_language is not None:
            count_params["lang_pattern"] = f"%{dto.filter_language}%"
        if dto.filter_year_from is not None:
            count_params["year_from"] = dto.filter_year_from
        if dto.filter_year_to is not None:
            count_params["year_to"] = dto.filter_year_to
        select_params = {**count_params, "limit_val": page.limit, "offset_val": page.offset}

    return count_sql, select_sql, count_params, select_params


def _model_to_book(model: BookModel) -> Book:
    file_size_bytes: float = float(model.file_size or 0.0)
    file_size_mb = round(file_size_bytes / 1_000_000, 6) if file_size_bytes else 0.0
    added_at = ensure_utc(model.added_date) if model.added_date is not None else utc_now()
    return Book(
        tenant_id=model.tenant_id,
        id=MkBookId(int(model.id)),
        title=model.title,
        author=model.author or "",
        author_id=model.author_id,
        description=model.description or "",
        category_id=model.category_id,
        file_url=model.file_url,
        cover_url=getattr(model, "cover_url", None),
        file_id=model.file_id,
        file_unique_id=model.file_unique_id,
        file_size_mb=file_size_mb,
        tags=model.tags or "",
        added_at=added_at,
        book_hash=model.book_hash or "",
        work_key=model.work_key,
        source_url=model.source_url,
        views=int(model.views or 0),
        downloads=int(model.downloads or 0),
        pub_year=model.pub_year,
        average_rating=float(getattr(model, "average_rating", None) or 0.0),
        review_count=int(getattr(model, "review_count", None) or 0),
        license_type=model.license_type,
        license_url=model.license_url,
        provenance_source=model.provenance_source,
        access_type=getattr(model, "access_type", "open") or "open",
        submitted_by=getattr(model, "submitted_by", None),
    )


class SqlalchemyBookRepo(BookRepo):
    """SQLAlchemy implementation of the ``BookRepo`` application port.

    Uses the correct ORM ``BookModel`` from ``book_models.py`` for read
    queries; falls back to ``text()`` for FTS and ILIKE search where
    SQLAlchemy ORM cannot express PostgreSQL-specific operators.
    """

    def __init__(self, session_factory: async_sessionmaker[AsyncSession]) -> None:
        self._session_factory = session_factory

    async def _resolve_author_id(self, session: AsyncSession, *, name: str, tenant_key: str) -> int | None:
        """Ensure an ``authors`` row exists for *name* and return its id (F3)."""
        normalized = name.strip()
        if not normalized:
            return None
        try:
            await session.execute(
                text(
                    "INSERT INTO authors (name, name_normalized, tenant_id) "
                    "VALUES (:name, :normalized, :tenant) "
                    "ON CONFLICT (tenant_id, name_normalized) DO NOTHING"
                ).bindparams(name=normalized, normalized=normalized, tenant=tenant_key)
            )
            result = await session.execute(
                text("SELECT id FROM authors WHERE tenant_id = :tenant AND name_normalized = :normalized").bindparams(
                    tenant=tenant_key, normalized=normalized
                )
            )
            return result.scalar_one_or_none()
        except (SQLAlchemyError, ConnectionError, TimeoutError) as exc:
            logger.error("[SqlalchemyBookRepo._resolve_author_id] name=%s: %s", normalized, exc, exc_info=True)
            return None

    async def find_by_hash(self, book_hash: str) -> Result[Book | None, AppError]:
        tenant_id = TenantContext.get()
        try:
            async with self._session_factory() as session:
                stmt = select(BookModel).where(BookModel.book_hash == book_hash)
                tenant_ids = _resolve_book_tenant_ids(str(tenant_id) if tenant_id is not None else None)
                if tenant_ids is not None:
                    stmt = stmt.where(BookModel.tenant_id.in_(tenant_ids))
                result = await session.execute(stmt)
                model = result.scalar_one_or_none()
            if model is None:
                return OkResult(None)
            return OkResult(_model_to_book(model))
        except (SQLAlchemyError, ConnectionError, TimeoutError) as exc:
            logger.error("[SqlalchemyBookRepo.find_by_hash] hash=%s: %s", book_hash, exc, exc_info=True)
            return ErrResult(AppError.UNAVAILABLE)

    async def get_by_id(self, book_id: BookId) -> Result[Book, AppError]:
        tenant_id = TenantContext.get()
        bid = int(book_id)
        try:
            async with self._session_factory() as session:
                stmt = select(BookModel).where(BookModel.id == bid)
                tenant_ids = _resolve_book_tenant_ids(str(tenant_id) if tenant_id is not None else None)
                if tenant_ids is not None:
                    stmt = stmt.where(BookModel.tenant_id.in_(tenant_ids))
                result = await session.execute(stmt)
                model = result.scalar_one_or_none()
            if model is None:
                return ErrResult(AppError.NOT_FOUND)
            return OkResult(_model_to_book(model))
        except (SQLAlchemyError, ConnectionError, TimeoutError) as exc:
            logger.error("[SqlalchemyBookRepo.get_by_id] bid=%d: %s", bid, exc, exc_info=True)
            return ErrResult(AppError.UNAVAILABLE)

    async def get_by_ids(
        self,
        book_ids: list[BookId],
    ) -> Result[dict[str, Book], AppError]:
        tenant_id = TenantContext.get()
        try:
            int_ids = [int(bid) for bid in book_ids]
            async with self._session_factory() as session:
                stmt = select(BookModel).where(BookModel.id.in_(int_ids))
                tenant_ids = _resolve_book_tenant_ids(str(tenant_id) if tenant_id is not None else None)
                if tenant_ids is not None:
                    stmt = stmt.where(BookModel.tenant_id.in_(tenant_ids))
                result = await session.execute(stmt)
                models = result.scalars().all()
            books: dict[str, Book] = {}
            for model in models:
                book = _model_to_book(model)
                books[str(book.id)] = book
            return OkResult(books)
        except (SQLAlchemyError, ConnectionError, TimeoutError) as exc:
            logger.error("[SqlalchemyBookRepo.get_by_ids] %s", exc, exc_info=True)
            return ErrResult(AppError.UNAVAILABLE)

    async def get_count(self) -> Result[int, AppError]:
        try:
            async with self._session_factory() as session:
                stmt = select(func.count(BookModel.id))
                tenant_id = TenantContext.get()
                if tenant_id is not None:
                    stmt = stmt.where(BookModel.tenant_id == str(tenant_id))
                result = await session.execute(stmt)
                total = result.scalar_one()
            return OkResult(total)
        except (SQLAlchemyError, ConnectionError, TimeoutError) as exc:
            logger.error("[SqlalchemyBookRepo.get_count] %s", exc, exc_info=True)
            return ErrResult(AppError.UNAVAILABLE)

    async def get_count_added_since(
        self,
        since: datetime,
    ) -> Result[int, AppError]:
        try:
            async with self._session_factory() as session:
                stmt = select(func.count(BookModel.id)).where(
                    BookModel.added_date >= since,
                )
                tenant_id = TenantContext.get()
                if tenant_id is not None:
                    stmt = stmt.where(BookModel.tenant_id == str(tenant_id))
                result = await session.execute(stmt)
                total = result.scalar_one()
            return OkResult(total)
        except (SQLAlchemyError, ConnectionError, TimeoutError) as exc:
            logger.error("[SqlalchemyBookRepo.get_count_added_since] %s", exc, exc_info=True)
            return ErrResult(AppError.UNAVAILABLE)

    async def get_books_by_category(
        self,
        category_id: int,
        limit: int = 500,
        offset: int = 0,
    ) -> Result[list[Book], AppError]:
        tenant_id = TenantContext.get()
        try:
            async with self._session_factory() as session:
                stmt = select(BookModel).where(BookModel.category_id == category_id)
                if tenant_id is not None:
                    stmt = stmt.where(BookModel.tenant_id == str(tenant_id))
                stmt = stmt.order_by(BookModel.id).limit(limit).offset(offset)
                result = await session.execute(stmt)
                models = result.scalars().all()
            return OkResult([_model_to_book(m) for m in models])
        except (SQLAlchemyError, ConnectionError, TimeoutError) as exc:
            logger.error("[SqlalchemyBookRepo.get_books_by_category] cid=%d: %s", category_id, exc, exc_info=True)
            return ErrResult(AppError.UNAVAILABLE)

    async def get_books_by_author(self, author_id: int, page: Page) -> Result[Paginated[Book], AppError]:
        """Return a page of books for the given *author_id* (F3)."""
        tenant_id = TenantContext.get()
        tenant_filter = "AND tenant_id = :sa_tenant" if tenant_id is not None else ""
        params: dict[str, Any] = {"aid": author_id}
        if tenant_id is not None:
            params["sa_tenant"] = str(tenant_id)
        count_sql = "SELECT COUNT(*) FROM books WHERE author_id = :aid {tenant_filter}"
        try:
            async with self._session_factory() as session:
                count_result = await session.execute(
                    text(count_sql.format(tenant_filter=tenant_filter)),
                    params,
                )
                total = int(count_result.scalar() or 0)
                select_params: dict[str, Any] = {
                    **params,
                    "limit_val": page.limit,
                    "offset_val": page.offset,
                }
                result = await session.execute(
                    text(_GET_BY_AUTHOR_SQL.format(tenant_filter=tenant_filter)),
                    select_params,
                )
                rows = result.all()
            books = [_row_to_book(r) for r in rows]
            return OkResult(Paginated(items=books, total=total, page=page))
        except (SQLAlchemyError, ConnectionError, TimeoutError) as exc:
            logger.error("[SqlalchemyBookRepo.get_books_by_author] aid=%d: %s", author_id, exc, exc_info=True)
            return ErrResult(AppError.UNAVAILABLE)

    async def add(self, book: Book) -> Result[BookId, AppError]:
        tenant_id = TenantContext.get()
        params = _book_to_params(book)
        try:
            async with self._session_factory() as session:
                # Prefer the request-scoped tenant; fall back to the entity's
                # tenant so the book and its linked author share the same scoping.
                effective_tenant = None
                if tenant_id is not None:
                    effective_tenant = str(tenant_id)
                elif book.tenant_id is not None:
                    effective_tenant = str(book.tenant_id)
                params["author_id"] = await self._resolve_author_id(
                    session, name=book.author, tenant_key=effective_tenant or ""
                )
                if effective_tenant:
                    sql = _INSERT_SQL.format(tenant_column=", tenant_id", tenant_value=", :sa_tenant")
                    params["sa_tenant"] = effective_tenant
                else:
                    sql = _INSERT_SQL.format(tenant_column="", tenant_value="")
                result = await session.execute(text(sql), params)
                row = result.one_or_none()
                await session.commit()

            if row is None:
                logger.debug(
                    "[SqlalchemyBookRepo.add] book_hash collision hash=%s title=%s",
                    book.book_hash,
                    book.title,
                )
                return ErrResult(AppError.CONFLICT)

            return OkResult(MkBookId(int(row[0])))
        except IntegrityError:
            return ErrResult(AppError.INVALID_INPUT)
        except (SQLAlchemyError, ConnectionError, TimeoutError) as exc:
            logger.error("[SqlalchemyBookRepo.add] %s", exc, exc_info=True)
            return ErrResult(AppError.INTERNAL)

    async def update(self, book: Book) -> Result[None, AppError]:
        tenant_id = TenantContext.get()
        bid = int(book.id)
        try:
            async with self._session_factory() as session:
                stmt = select(BookModel).where(BookModel.id == bid)
                if tenant_id is not None:
                    stmt = stmt.where(BookModel.tenant_id == str(tenant_id))
                result = await session.execute(stmt)
                model = result.scalar_one_or_none()
                if model is None:
                    return ErrResult(AppError.NOT_FOUND)

                author_key = str(tenant_id) if tenant_id is not None else str(book.tenant_id)
                model.author_id = await self._resolve_author_id(session, name=book.author, tenant_key=author_key)
                model.title = book.title
                model.author = book.author
                model.description = book.description
                model.category_id = book.category_id
                model.file_id = book.file_id
                model.file_unique_id = book.file_unique_id
                model.file_size = round(book.file_size_mb * 1_000_000, 2)
                model.tags = book.tags
                model.book_hash = book.book_hash
                model.work_key = book.work_key
                model.source_url = book.source_url
                model.views = book.views
                model.downloads = book.downloads
                model.pub_year = book.pub_year
                model.file_url = book.file_url
                model.cover_url = book.cover_url
                model.license_type = book.license_type
                model.license_url = book.license_url
                model.provenance_source = book.provenance_source
                model.access_type = book.access_type or "open"
                model.submitted_by = book.submitted_by

                await session.commit()
            return OkResult(None)
        except IntegrityError:
            return ErrResult(AppError.INVALID_INPUT)
        except (SQLAlchemyError, ConnectionError, TimeoutError) as exc:
            logger.error("[SqlalchemyBookRepo.update] bid=%d: %s", bid, exc, exc_info=True)
            return ErrResult(AppError.INTERNAL)

    async def delete(self, book_id: int) -> Result[None, AppError]:
        """Permanently remove a ``Book`` row (DD1 orphan cleanup)."""
        tenant_id = TenantContext.get()
        try:
            async with self._session_factory() as session:
                stmt = delete(BookModel).where(BookModel.id == book_id)
                if tenant_id is not None:
                    stmt = stmt.where(BookModel.tenant_id == str(tenant_id))
                result = await session.execute(stmt)
                await session.commit()
            if result.rowcount == 0:
                return ErrResult(AppError.NOT_FOUND)
            return OkResult(None)
        except (SQLAlchemyError, ConnectionError, TimeoutError) as exc:
            logger.error("[SqlalchemyBookRepo.delete] bid=%d: %s", book_id, exc, exc_info=True)
            return ErrResult(AppError.INTERNAL)

    async def increment_views(self, book_id: BookId) -> Result[None, AppError]:
        """Atomically increment ``views`` for one book (best-effort)."""
        tenant_id = TenantContext.get()
        bid = int(book_id)
        try:
            async with self._session_factory() as session:
                if tenant_id is not None:
                    stmt = text(
                        "UPDATE books SET views = views + 1 WHERE id = :bid AND tenant_id = :sa_tenant"
                    ).bindparams(bid=bid, sa_tenant=str(tenant_id))
                else:
                    stmt = text("UPDATE books SET views = views + 1 WHERE id = :bid").bindparams(bid=bid)
                await session.execute(stmt)
                await session.commit()
            return OkResult(None)
        except (SQLAlchemyError, ConnectionError, TimeoutError) as exc:
            logger.error("[SqlalchemyBookRepo.increment_views] bid=%d: %s", bid, exc, exc_info=True)
            return ErrResult(AppError.INTERNAL)

    async def get_trending_books(
        self,
        limit: int = 10,
        *,
        days: int = 30,
    ) -> Result[list[Book], AppError]:
        tenant_id = TenantContext.get()
        try:
            async with self._session_factory() as session:
                stmt = select(BookModel).where(
                    BookModel.added_date
                    >= func.now()
                    - bindparam(
                        "interval",
                        value=timedelta(days=days),
                        type_=Interval(),
                    ),
                )
                if tenant_id is not None:
                    stmt = stmt.where(BookModel.tenant_id == str(tenant_id))
                stmt = stmt.order_by(BookModel.views.desc(), BookModel.downloads.desc()).limit(limit)
                result = await session.execute(stmt)
                models = result.scalars().all()
            return OkResult([_model_to_book(m) for m in models])
        except (SQLAlchemyError, ConnectionError, TimeoutError) as exc:
            logger.error("[SqlalchemyBookRepo.get_trending_books] %s", exc, exc_info=True)
            return ErrResult(AppError.UNAVAILABLE)

    async def get_new_arrivals(
        self,
        limit: int = 10,
    ) -> Result[list[Book], AppError]:
        tenant_id = TenantContext.get()
        try:
            async with self._session_factory() as session:
                stmt = select(BookModel)
                if tenant_id is not None:
                    stmt = stmt.where(BookModel.tenant_id == str(tenant_id))
                stmt = stmt.order_by(BookModel.added_date.desc(), BookModel.id.desc()).limit(limit)
                result = await session.execute(stmt)
                models = result.scalars().all()
            return OkResult([_model_to_book(m) for m in models])
        except (SQLAlchemyError, ConnectionError, TimeoutError) as exc:
            logger.error("[SqlalchemyBookRepo.get_new_arrivals] %s", exc, exc_info=True)
            return ErrResult(AppError.UNAVAILABLE)

    async def get_category_counts(self) -> Result[dict[int, int], AppError]:
        try:
            async with self._session_factory() as session:
                stmt = (
                    select(
                        BookModel.category_id,
                        func.count(BookModel.id),
                    )
                    .where(
                        BookModel.category_id.isnot(None),
                    )
                    .group_by(BookModel.category_id)
                )
                tenant_id = TenantContext.get()
                if tenant_id is not None:
                    stmt = stmt.where(BookModel.tenant_id == str(tenant_id))
                result = await session.execute(stmt)
                rows = result.all()
            return OkResult({row[0]: int(row[1]) for row in rows if row[0] is not None})
        except (SQLAlchemyError, ConnectionError, TimeoutError) as exc:
            logger.error("[SqlalchemyBookRepo.get_category_counts] %s", exc, exc_info=True)
            return ErrResult(AppError.UNAVAILABLE)

    async def get_top_authors(
        self,
        limit: int = 10,
    ) -> Result[list[tuple[str, int]], AppError]:
        try:
            async with self._session_factory() as session:
                tenant_id = TenantContext.get()
                book_count = func.count(BookModel.id).label("book_count")
                normalized = (
                    select(AuthorModel.name.label("author_name"), book_count)
                    .join(AuthorModel, BookModel.author_id == AuthorModel.id)
                    .where(BookModel.author_id.isnot(None))
                    .group_by(AuthorModel.id)
                )
                legacy = (
                    select(BookModel.author.label("author_name"), book_count)
                    .where(
                        BookModel.author_id.is_(None),
                        BookModel.author.isnot(None),
                        BookModel.author != "",
                    )
                    .group_by(BookModel.author)
                )
                if tenant_id is not None:
                    normalized = normalized.where(BookModel.tenant_id == str(tenant_id))
                    legacy = legacy.where(BookModel.tenant_id == str(tenant_id))
                stmt = union_all(normalized, legacy).order_by(book_count.desc()).limit(limit)
                result = await session.execute(stmt)
                rows = result.all()
            return OkResult([(str(row[0]), int(row[1])) for row in rows])
        except (SQLAlchemyError, ConnectionError, TimeoutError) as exc:
            logger.error("[SqlalchemyBookRepo.get_top_authors] %s", exc, exc_info=True)
            return ErrResult(AppError.UNAVAILABLE)

    async def get_discover_seasonal(
        self,
    ) -> Result[list[dict], AppError]:
        try:
            async with self._session_factory() as session:
                result = await session.execute(
                    text("""
                        SELECT id, title, description, year, month, book_ids, sort_order
                        FROM discover_seasonal
                        WHERE is_active = true
                        ORDER BY sort_order ASC, id ASC
                    """),
                )
                rows = result.all()
            return OkResult(
                [
                    {
                        "id": int(r[0]),
                        "title": str(r[1]),
                        "description": str(r[2] or ""),
                        "year": int(r[3]),
                        "month": int(r[4]) if r[4] is not None else None,
                        "book_ids": list(r[5]) if r[5] else [],
                        "sort_order": int(r[6]),
                    }
                    for r in rows
                ]
            )
        except (SQLAlchemyError, ConnectionError, TimeoutError) as exc:
            logger.error("[SqlalchemyBookRepo.get_discover_seasonal] %s", exc, exc_info=True)
            return ErrResult(AppError.UNAVAILABLE)

    async def search(self, query: SearchQueryDTO) -> Result[Paginated[Book], AppError]:
        raw_query = (query.query or "").strip()
        pagination_dto = query.pagination

        cat_fragment = "AND category_id = :category_id" if query.filter_category_id is not None else ""
        lang_fragment = "AND tags ILIKE :lang_pattern" if query.filter_language is not None else ""
        year_fragment = ""
        if query.filter_year_from is not None:
            year_fragment += " AND pub_year >= :year_from"
        if query.filter_year_to is not None:
            year_fragment += " AND pub_year <= :year_to"
        tenant_fragment, tenant_params = _book_tenant_filter()

        page_params: dict[str, Any] = dict(tenant_params)
        if query.filter_category_id is not None:
            page_params["category_id"] = int(query.filter_category_id)
        if query.filter_language is not None:
            page_params["lang_pattern"] = f"%{query.filter_language}%"
        if query.filter_year_from is not None:
            page_params["year_from"] = query.filter_year_from
        if query.filter_year_to is not None:
            page_params["year_to"] = query.filter_year_to

        is_browse = not raw_query and query.filter_category_id is not None

        try:
            async with self._session_factory() as session:
                if is_browse:
                    count_sql = _BROWSE_COUNT_SQL.format(
                        category_filter=cat_fragment,
                        language_filter=lang_fragment,
                        year_filter=year_fragment,
                        tenant_filter=tenant_fragment,
                    )
                    order = _order_clause(query.sort, use_fts=False)
                    select_sql = _BROWSE_SELECT_SQL.format(
                        category_filter=cat_fragment,
                        language_filter=lang_fragment,
                        year_filter=year_fragment,
                        tenant_filter=tenant_fragment,
                        order_clause=order,
                    )
                    count_result = await session.execute(text(count_sql), page_params)
                    total = int(count_result.scalar() or 0)
                    select_params = {
                        **page_params,
                        "limit_val": pagination_dto.limit,
                        "offset_val": pagination_dto.offset,
                    }
                    select_result = await session.execute(text(select_sql), select_params)
                    rows = select_result.all()
                elif not raw_query:
                    page_obj = (
                        Page(limit=pagination_dto.limit, offset=pagination_dto.offset) if pagination_dto else None
                    )
                    return OkResult(Paginated(items=[], total=0, page=page_obj))
                else:
                    token_count = len(raw_query.split())
                    use_fts = token_count >= 2
                    count_sql, select_sql, count_params, select_params = _build_search_params(
                        query,
                        use_fts=use_fts,
                    )
                    count_result = await session.execute(text(count_sql), count_params)
                    total = int(count_result.scalar() or 0)
                    select_result = await session.execute(text(select_sql), select_params)
                    rows = select_result.all()

            loop = asyncio.get_event_loop()
            books = await loop.run_in_executor(
                None,
                lambda: [_row_to_book(r._mapping) for r in rows],
            )
            page_obj = Page(limit=pagination_dto.limit, offset=pagination_dto.offset) if pagination_dto else None
            return OkResult(Paginated(items=books, total=total, page=page_obj))
        except (SQLAlchemyError, ConnectionError, TimeoutError) as exc:
            logger.error("[SqlalchemyBookRepo.search] query=%r: %s", raw_query, exc, exc_info=True)
            return ErrResult(AppError.INTERNAL)
