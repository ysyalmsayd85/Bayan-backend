"""SQLAlchemy adapter for the CategoryRepo application port.

Uses SQLAlchemy Core ``text()`` for queries to match the deployed schema
exactly (``categories`` uses INTEGER PK, TEXT columns).  A later phase can
switch to ORM models when the schema converges.
"""

from __future__ import annotations

import asyncio
import logging
import time

from sqlalchemy import text
from sqlalchemy.exc import IntegrityError, SQLAlchemyError
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from application.ports.repositories.category_repo import CategoryRepo
from domain.entities.category import Category
from shared.errors import AppError
from shared.ids import TenantId
from shared.result import Result
from shared.tenant_context import TenantContext

__all__ = ["SqlalchemyCategoryRepo"]

logger = logging.getLogger(__name__)

_CACHE_TTL_SECONDS: float = 60.0


class SqlalchemyCategoryRepo(CategoryRepo):
    """SQLAlchemy implementation of the ``CategoryRepo`` port.

    Maintains the same in-process TTL cache as the asyncpg-based
    ``PostgresCategoryRepo`` so the migration is transparent to callers.
    """

    def __init__(self, session_factory: async_sessionmaker[AsyncSession]) -> None:
        self._session_factory = session_factory
        self._cache: dict[int, Category] | None = None
        self._cache_expires_at: float = 0.0
        self._lock: asyncio.Lock | None = None

    def _get_lock(self) -> asyncio.Lock:
        if self._lock is None:
            self._lock = asyncio.Lock()
        return self._lock

    def _is_cache_warm(self) -> bool:
        return self._cache is not None and time.monotonic() < self._cache_expires_at

    def _populate_cache(self, categories: list[Category]) -> None:
        self._cache = {c.id: c for c in categories}
        self._cache_expires_at = time.monotonic() + _CACHE_TTL_SECONDS

    def _invalidate_cache(self) -> None:
        self._cache = None
        self._cache_expires_at = 0.0

    # ── get_all ───────────────────────────────────────────────

    async def get_all(self) -> Result[list[Category], AppError]:
        async with self._get_lock():
            cache_snapshot = self._cache
            if self._is_cache_warm() and cache_snapshot is not None:
                return Result.ok(list(cache_snapshot.values()))

            try:
                tenant_id = TenantContext.get()
                async with self._session_factory() as session:
                    if tenant_id is not None:
                        result = await session.execute(
                            text(
                                "SELECT id, name, parent_id FROM categories"
                                " WHERE tenant_id = :tenant_id ORDER BY id ASC"
                            ),
                            {"tenant_id": str(tenant_id)},
                        )
                    else:
                        result = await session.execute(
                            text("SELECT id, name, parent_id FROM categories ORDER BY id ASC"),
                        )
                    rows = result.all()

                categories = [
                    Category(
                        tenant_id=TenantId(tenant_id) if tenant_id is not None else TenantId(""),
                        id=int(r[0]),
                        name=str(r[1]),
                        parent_id=int(r[2]) if r[2] is not None else None,
                    )
                    for r in rows
                ]
                self._populate_cache(categories)
                return Result.ok(categories)

            except (SQLAlchemyError, ConnectionError, TimeoutError) as exc:
                logger.error("[get_all] DB error: %s", exc, exc_info=True)
                return Result.err(AppError.UNAVAILABLE)

    # ── get_by_id ─────────────────────────────────────────────

    async def get_by_id(self, category_id: int) -> Result[Category, AppError]:
        cache_snapshot = self._cache
        if self._is_cache_warm() and cache_snapshot is not None:
            cached = cache_snapshot.get(category_id)
            if cached is not None:
                return Result.ok(cached)

        tenant_id = TenantContext.get()
        try:
            async with self._session_factory() as session:
                if tenant_id is not None:
                    result = await session.execute(
                        text("SELECT id, name, parent_id FROM categories WHERE id = :cid AND tenant_id = :tenant_id"),
                        {"cid": category_id, "tenant_id": str(tenant_id)},
                    )
                else:
                    result = await session.execute(
                        text("SELECT id, name, parent_id FROM categories WHERE id = :cid"),
                        {"cid": category_id},
                    )
                row = result.one_or_none()

            if row is None:
                return Result.err(AppError.NOT_FOUND)

            return Result.ok(
                Category(
                    tenant_id=TenantId(tenant_id) if tenant_id is not None else TenantId(""),
                    id=int(row[0]),
                    name=str(row[1]),
                    parent_id=int(row[2]) if row[2] is not None else None,
                )
            )

        except (SQLAlchemyError, ConnectionError, TimeoutError) as exc:
            logger.error("[get_by_id] DB error cid=%d: %s", category_id, exc, exc_info=True)
            return Result.err(AppError.UNAVAILABLE)

    # ── save ──────────────────────────────────────────────────

    async def save(self, category: Category) -> Result[None, AppError]:
        tenant_id = TenantContext.get()
        try:
            async with self._session_factory() as session:
                if tenant_id is not None:
                    await session.execute(
                        text("""
                            INSERT INTO categories (id, name, parent_id, tenant_id)
                            VALUES (:id, :name, :parent_id, :tenant_id)
                            ON CONFLICT (id) DO UPDATE SET
                                name      = EXCLUDED.name,
                                parent_id = EXCLUDED.parent_id
                        """),
                        {
                            "id": category.id,
                            "name": category.name,
                            "parent_id": category.parent_id,
                            "tenant_id": str(tenant_id),
                        },
                    )
                else:
                    await session.execute(
                        text("""
                            INSERT INTO categories (id, name, parent_id)
                            VALUES (:id, :name, :parent_id)
                            ON CONFLICT (id) DO UPDATE SET
                                name      = EXCLUDED.name,
                                parent_id = EXCLUDED.parent_id
                        """),
                        {
                            "id": category.id,
                            "name": category.name,
                            "parent_id": category.parent_id,
                        },
                    )
                await session.commit()

            self._invalidate_cache()
            logger.debug("[save] Category id=%d persisted; cache invalidated.", category.id)
            return Result.ok(None)

        except IntegrityError:
            return Result.err(AppError.INVALID_INPUT)
        except (SQLAlchemyError, ConnectionError, TimeoutError) as exc:
            logger.error("[save] DB error cid=%d: %s", category.id, exc, exc_info=True)
            return Result.err(AppError.INTERNAL)
