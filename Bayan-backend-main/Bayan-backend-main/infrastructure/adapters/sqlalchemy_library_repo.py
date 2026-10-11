from __future__ import annotations

import logging
from datetime import UTC, datetime

from sqlalchemy import delete, func, select, update
from sqlalchemy.dialects.postgresql import insert as pg_insert
from sqlalchemy.exc import SQLAlchemyError
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from application.ports.repositories.library_repo import LibraryRepo
from domain.entities.collection import Collection
from domain.entities.recently_viewed import RecentlyViewed
from domain.entities.saved_book import SavedBook
from infrastructure.database.auth_models import (
    CollectionBookModel,
    CollectionModel,
    RecentlyViewModel,
    SavedBookModel,
)
from shared.errors import AppError
from shared.ids import UserId
from shared.result import Err, Ok, Result

logger = logging.getLogger(__name__)


class SqlalchemyLibraryRepo(LibraryRepo):
    def __init__(self, session_factory: async_sessionmaker[AsyncSession]) -> None:
        self._session_factory = session_factory

    # ── Saved books ────────────────────────────────────────────

    async def get_saved_books(self, user_id: UserId) -> Result[list[SavedBook], AppError]:
        try:
            async with self._session_factory() as session:
                stmt = (
                    select(SavedBookModel)
                    .where(SavedBookModel.user_id == str(user_id))
                    .order_by(SavedBookModel.saved_at.desc())
                )
                result = await session.execute(stmt)
                models = result.scalars().all()
            return Ok([SavedBook(user_id=UserId(m.user_id), book_id=m.book_id, saved_at=m.saved_at) for m in models])
        except (SQLAlchemyError, ConnectionError, TimeoutError) as exc:
            logger.error("[LibraryRepo.get_saved_books] %s", exc, exc_info=True)
            return Err(AppError.UNAVAILABLE)

    async def save_book(self, user_id: UserId, book_id: int) -> Result[None, AppError]:
        try:
            async with self._session_factory() as session:
                # Idempotent UPSERT: composite PK (user_id, book_id) means a
                # concurrent duplicate save simply does nothing instead of
                # surfacing a TOCTOU race / IntegrityError to the caller.
                stmt = (
                    pg_insert(SavedBookModel)
                    .values(user_id=str(user_id), book_id=book_id)
                    .on_conflict_do_nothing(index_elements=["user_id", "book_id"])
                )
                await session.execute(stmt)
                await session.commit()
            return Ok(None)
        except (SQLAlchemyError, ConnectionError, TimeoutError) as exc:
            logger.error("[LibraryRepo.save_book] %s", exc, exc_info=True)
            return Err(AppError.UNAVAILABLE)

    async def unsave_book(self, user_id: UserId, book_id: int) -> Result[None, AppError]:
        try:
            async with self._session_factory() as session:
                stmt = delete(SavedBookModel).where(
                    SavedBookModel.user_id == str(user_id),
                    SavedBookModel.book_id == book_id,
                )
                await session.execute(stmt)
                await session.commit()
            return Ok(None)
        except (SQLAlchemyError, ConnectionError, TimeoutError) as exc:
            logger.error("[LibraryRepo.unsave_book] %s", exc, exc_info=True)
            return Err(AppError.UNAVAILABLE)

    async def is_book_saved(self, user_id: UserId, book_id: int) -> Result[bool, AppError]:
        try:
            async with self._session_factory() as session:
                stmt = select(SavedBookModel).where(
                    SavedBookModel.user_id == str(user_id),
                    SavedBookModel.book_id == book_id,
                )
                result = await session.execute(stmt)
                model = result.scalar_one_or_none()
            return Ok(model is not None)
        except (SQLAlchemyError, ConnectionError, TimeoutError) as exc:
            logger.error("[LibraryRepo.is_book_saved] %s", exc, exc_info=True)
            return Err(AppError.UNAVAILABLE)

    async def count_saved_books(self, user_id: UserId) -> Result[int, AppError]:
        try:
            async with self._session_factory() as session:
                stmt = select(func.count()).select_from(SavedBookModel).where(SavedBookModel.user_id == str(user_id))
                result = await session.execute(stmt)
                count = result.scalar_one()
            return Ok(count)
        except (SQLAlchemyError, ConnectionError, TimeoutError) as exc:
            logger.error("[LibraryRepo.count_saved_books] %s", exc, exc_info=True)
            return Err(AppError.UNAVAILABLE)

    # ── Collections ────────────────────────────────────────────

    async def get_collections(self, user_id: UserId) -> Result[list[Collection], AppError]:
        try:
            async with self._session_factory() as session:
                # Single query with subquery for book counts (avoids N+1)
                count_sq = (
                    select(
                        CollectionBookModel.collection_id,
                        func.count(CollectionBookModel.book_id).label("book_count"),
                    )
                    .group_by(CollectionBookModel.collection_id)
                    .subquery()
                )
                stmt = (
                    select(
                        CollectionModel,
                        func.coalesce(count_sq.c.book_count, 0).label("book_count"),
                    )
                    .outerjoin(count_sq, CollectionModel.id == count_sq.c.collection_id)
                    .where(CollectionModel.user_id == str(user_id))
                    .order_by(CollectionModel.created_at.desc())
                )
                result = await session.execute(stmt)
                rows = result.all()

                # `select(CollectionModel, book_count)` yields 2-tuples — the
                # model is the first element and the count the second, so the
                # model columns have to be read off the tuple, not the row.
                collections = [
                    Collection(
                        id=model.id,
                        user_id=UserId(model.user_id),
                        name=model.name,
                        description=model.description,
                        book_count=book_count,
                        created_at=model.created_at,
                    )
                    for model, book_count in rows
                ]
            return Ok(collections)
        except (SQLAlchemyError, ConnectionError, TimeoutError) as exc:
            logger.error("[LibraryRepo.get_collections] %s", exc, exc_info=True)
            return Err(AppError.UNAVAILABLE)

    async def get_collection(self, collection_id: str) -> Result[Collection, AppError]:
        try:
            async with self._session_factory() as session:
                count_sq = (
                    select(
                        CollectionBookModel.collection_id,
                        func.count(CollectionBookModel.book_id).label("book_count"),
                    )
                    .where(CollectionBookModel.collection_id == collection_id)
                    .group_by(CollectionBookModel.collection_id)
                    .subquery()
                )
                stmt = (
                    select(
                        CollectionModel,
                        func.coalesce(count_sq.c.book_count, 0).label("book_count"),
                    )
                    .outerjoin(count_sq, CollectionModel.id == count_sq.c.collection_id)
                    .where(CollectionModel.id == collection_id)
                )
                result = await session.execute(stmt)
                row = result.one_or_none()
                if row is None:
                    return Err(AppError.NOT_FOUND)
                model, book_count = row
            return Ok(
                Collection(
                    id=model.id,
                    user_id=UserId(model.user_id),
                    name=model.name,
                    description=model.description or "",
                    book_count=book_count,
                    created_at=model.created_at,
                )
            )
        except (SQLAlchemyError, ConnectionError, TimeoutError) as exc:
            logger.error("[LibraryRepo.get_collection] %s", exc, exc_info=True)
            return Err(AppError.UNAVAILABLE)

    async def create_collection(self, collection: Collection) -> Result[Collection, AppError]:
        try:
            async with self._session_factory() as session:
                model = CollectionModel(
                    id=collection.id,
                    user_id=str(collection.user_id),
                    name=collection.name,
                    description=collection.description,
                )
                session.add(model)
                await session.commit()
            return Ok(collection)
        except (SQLAlchemyError, ConnectionError, TimeoutError) as exc:
            logger.error("[LibraryRepo.create_collection] %s", exc, exc_info=True)
            return Err(AppError.UNAVAILABLE)

    async def update_collection(
        self,
        collection_id: str,
        name: str | None,
        description: str | None,
    ) -> Result[None, AppError]:
        try:
            async with self._session_factory() as session:
                values: dict = {}
                if name is not None:
                    values["name"] = name
                if description is not None:
                    values["description"] = description
                if values:
                    stmt = update(CollectionModel).where(CollectionModel.id == collection_id).values(**values)
                    await session.execute(stmt)
                    await session.commit()
            return Ok(None)
        except (SQLAlchemyError, ConnectionError, TimeoutError) as exc:
            logger.error("[LibraryRepo.update_collection] %s", exc, exc_info=True)
            return Err(AppError.UNAVAILABLE)

    async def delete_collection(self, collection_id: str) -> Result[None, AppError]:
        try:
            async with self._session_factory() as session:
                stmt = delete(CollectionModel).where(CollectionModel.id == collection_id)
                await session.execute(stmt)
                await session.commit()
            return Ok(None)
        except (SQLAlchemyError, ConnectionError, TimeoutError) as exc:
            logger.error("[LibraryRepo.delete_collection] %s", exc, exc_info=True)
            return Err(AppError.UNAVAILABLE)

    async def add_book_to_collection(
        self,
        collection_id: str,
        book_id: int,
    ) -> Result[None, AppError]:
        try:
            async with self._session_factory() as session:
                # Idempotent UPSERT: composite PK (collection_id, book_id)
                # means a concurrent/repeated add becomes a no-op instead of
                # surfacing a TOCTOU race / IntegrityError to the caller
                # (L1/LB1).
                stmt = (
                    pg_insert(CollectionBookModel)
                    .values(collection_id=collection_id, book_id=book_id)
                    .on_conflict_do_nothing(index_elements=["collection_id", "book_id"])
                )
                await session.execute(stmt)
                await session.commit()
            return Ok(None)
        except (SQLAlchemyError, ConnectionError, TimeoutError) as exc:
            logger.error("[LibraryRepo.add_book_to_collection] %s", exc, exc_info=True)
            return Err(AppError.UNAVAILABLE)

    async def remove_book_from_collection(
        self,
        collection_id: str,
        book_id: int,
    ) -> Result[None, AppError]:
        try:
            async with self._session_factory() as session:
                stmt = delete(CollectionBookModel).where(
                    CollectionBookModel.collection_id == collection_id,
                    CollectionBookModel.book_id == book_id,
                )
                await session.execute(stmt)
                await session.commit()
            return Ok(None)
        except (SQLAlchemyError, ConnectionError, TimeoutError) as exc:
            logger.error("[LibraryRepo.remove_book_from_collection] %s", exc, exc_info=True)
            return Err(AppError.UNAVAILABLE)

    async def get_collection_book_count(self, collection_id: str) -> Result[int, AppError]:
        try:
            async with self._session_factory() as session:
                stmt = (
                    select(func.count())
                    .select_from(CollectionBookModel)
                    .where(CollectionBookModel.collection_id == collection_id)
                )
                result = await session.execute(stmt)
                count = result.scalar_one()
            return Ok(count)
        except (SQLAlchemyError, ConnectionError, TimeoutError) as exc:
            logger.error("[LibraryRepo.get_collection_book_count] %s", exc, exc_info=True)
            return Err(AppError.UNAVAILABLE)

    async def get_collections_by_book(
        self,
        user_id: UserId,
        book_id: int,
    ) -> Result[list[str], AppError]:
        try:
            async with self._session_factory() as session:
                stmt = (
                    select(CollectionBookModel.collection_id)
                    .join(CollectionModel, CollectionModel.id == CollectionBookModel.collection_id)
                    .where(
                        CollectionModel.user_id == str(user_id),
                        CollectionBookModel.book_id == book_id,
                    )
                )
                result = await session.execute(stmt)
                collection_ids = list(result.scalars().all())
            return Ok(collection_ids)
        except (SQLAlchemyError, ConnectionError, TimeoutError) as exc:
            logger.error("[LibraryRepo.get_collections_by_book] %s", exc, exc_info=True)
            return Err(AppError.UNAVAILABLE)

    # ── Recently viewed ────────────────────────────────────────

    async def get_recently_viewed(
        self,
        user_id: UserId,
        limit: int = 50,
    ) -> Result[list[RecentlyViewed], AppError]:
        try:
            async with self._session_factory() as session:
                stmt = (
                    select(RecentlyViewModel)
                    .where(RecentlyViewModel.user_id == str(user_id))
                    .order_by(RecentlyViewModel.viewed_at.desc())
                    .limit(limit)
                )
                result = await session.execute(stmt)
                models = result.scalars().all()
            return Ok(
                [RecentlyViewed(user_id=UserId(m.user_id), book_id=m.book_id, viewed_at=m.viewed_at) for m in models]
            )
        except (SQLAlchemyError, ConnectionError, TimeoutError) as exc:
            logger.error("[LibraryRepo.get_recently_viewed] %s", exc, exc_info=True)
            return Err(AppError.UNAVAILABLE)

    async def record_recently_viewed(
        self,
        user_id: UserId,
        book_id: int,
    ) -> Result[None, AppError]:
        try:
            async with self._session_factory() as session:
                # Atomic UPSERT (ON CONFLICT ... DO UPDATE) — removes the
                # check-then-insert race and the need for a separate update
                # statement. Composite PK (user_id, book_id) drives the conflict.
                stmt = (
                    pg_insert(RecentlyViewModel)
                    .values(user_id=str(user_id), book_id=book_id)
                    .on_conflict_do_update(
                        index_elements=["user_id", "book_id"],
                        set_={"viewed_at": datetime.now(UTC)},
                    )
                )
                await session.execute(stmt)
                await session.commit()
            return Ok(None)
        except (SQLAlchemyError, ConnectionError, TimeoutError) as exc:
            logger.error("[LibraryRepo.record_recently_viewed] %s", exc, exc_info=True)
            return Err(AppError.UNAVAILABLE)

    async def cleanup_old_recently_viewed(
        self,
        user_id: UserId,
        max_entries: int = 50,
    ) -> Result[None, AppError]:
        try:
            async with self._session_factory() as session:
                stmt = (
                    select(RecentlyViewModel.viewed_at)
                    .where(RecentlyViewModel.user_id == str(user_id))
                    .order_by(RecentlyViewModel.viewed_at.desc())
                    .offset(max_entries - 1)
                    .limit(1)
                )
                result = await session.execute(stmt)
                threshold = result.scalar_one_or_none()
                if threshold is not None:
                    delete_stmt = delete(RecentlyViewModel).where(
                        RecentlyViewModel.user_id == str(user_id),
                        RecentlyViewModel.viewed_at < threshold,
                    )
                    await session.execute(delete_stmt)
                    await session.commit()
            return Ok(None)
        except (SQLAlchemyError, ConnectionError, TimeoutError) as exc:
            logger.error("[LibraryRepo.cleanup_old_recently_viewed] %s", exc, exc_info=True)
            return Err(AppError.UNAVAILABLE)
