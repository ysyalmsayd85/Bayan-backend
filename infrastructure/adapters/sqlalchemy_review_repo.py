from __future__ import annotations

import logging

from sqlalchemy import case, delete, func, select, update
from sqlalchemy.exc import IntegrityError, SQLAlchemyError
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from application.ports.repositories.review_repo import ReviewRepo
from domain.entities.review import Review
from infrastructure.database.book_models import BookModel
from infrastructure.database.review_models import ReviewHelpfulModel, ReviewModel
from shared.errors import AppError
from shared.ids import UserId
from shared.result import Err, Ok, Result

logger = logging.getLogger(__name__)


class SqlalchemyReviewRepo(ReviewRepo):
    def __init__(self, session_factory: async_sessionmaker[AsyncSession]) -> None:
        self._session_factory = session_factory

    async def get_reviews_by_book(
        self,
        book_id: int,
        limit: int | None = None,
        offset: int = 0,
    ) -> Result[list[Review], AppError]:
        try:
            async with self._session_factory() as session:
                stmt = select(ReviewModel).where(ReviewModel.book_id == book_id).order_by(ReviewModel.created_at.desc())
                if limit is not None:
                    stmt = stmt.limit(limit).offset(max(offset, 0))
                result = await session.execute(stmt)
                models = result.scalars().all()
            return Ok(
                [
                    Review(
                        id=m.id,
                        user_id=UserId(m.user_id),
                        book_id=m.book_id,
                        rating=m.rating,
                        text=m.text,
                        helpful_count=m.helpful_count,
                        created_at=m.created_at,
                    )
                    for m in models
                ]
            )
        except (SQLAlchemyError, ConnectionError, TimeoutError) as exc:
            logger.error("[ReviewRepo.get_reviews_by_book] %s", exc, exc_info=True)
            return Err(AppError.UNAVAILABLE)

    async def get_reviews_by_user(self, user_id: UserId) -> Result[list[Review], AppError]:
        try:
            async with self._session_factory() as session:
                stmt = (
                    select(ReviewModel)
                    .where(ReviewModel.user_id == str(user_id))
                    .order_by(ReviewModel.created_at.desc())
                )
                result = await session.execute(stmt)
                models = result.scalars().all()
            return Ok(
                [
                    Review(
                        id=m.id,
                        user_id=UserId(m.user_id),
                        book_id=m.book_id,
                        rating=m.rating,
                        text=m.text,
                        helpful_count=m.helpful_count,
                        created_at=m.created_at,
                    )
                    for m in models
                ]
            )
        except (SQLAlchemyError, ConnectionError, TimeoutError) as exc:
            logger.error("[ReviewRepo.get_reviews_by_user] %s", exc, exc_info=True)
            return Err(AppError.UNAVAILABLE)

    async def get_review(self, review_id: str) -> Result[Review, AppError]:
        try:
            async with self._session_factory() as session:
                stmt = select(ReviewModel).where(ReviewModel.id == review_id)
                result = await session.execute(stmt)
                model = result.scalar_one_or_none()
            if model is None:
                return Err(AppError.NOT_FOUND)
            return Ok(
                Review(
                    id=model.id,
                    user_id=UserId(model.user_id),
                    book_id=model.book_id,
                    rating=model.rating,
                    text=model.text,
                    helpful_count=model.helpful_count,
                    created_at=model.created_at,
                )
            )
        except (SQLAlchemyError, ConnectionError, TimeoutError) as exc:
            logger.error("[ReviewRepo.get_review] %s", exc, exc_info=True)
            return Err(AppError.UNAVAILABLE)

    async def create_review(self, review: Review) -> Result[Review, AppError]:
        try:
            async with self._session_factory() as session:
                stmt = (
                    select(func.count())
                    .select_from(ReviewModel)
                    .where(
                        ReviewModel.user_id == str(review.user_id),
                        ReviewModel.book_id == review.book_id,
                    )
                )
                count_result = await session.execute(stmt)
                if count_result.scalar() > 0:
                    return Err(AppError.CONFLICT)
                model = ReviewModel(
                    id=review.id,
                    user_id=str(review.user_id),
                    book_id=review.book_id,
                    rating=review.rating,
                    text=review.text,
                )
                session.add(model)
                await session.commit()
            return Ok(review)
        except IntegrityError as exc:
            # Unique(user_id, book_id) constraint closes the check-then-insert
            # TOCTOU window: two concurrent creates for the same (user, book)
            # both survive the pre-check, but only one INSERT wins.
            logger.info("[ReviewRepo.create_review] duplicate review: %s", exc)
            return Err(AppError.CONFLICT)
        except (SQLAlchemyError, ConnectionError, TimeoutError) as exc:
            logger.error("[ReviewRepo.create_review] %s", exc, exc_info=True)
            return Err(AppError.UNAVAILABLE)

    async def delete_review(self, review_id: str, user_id: UserId) -> Result[None, AppError]:
        try:
            async with self._session_factory() as session:
                stmt = delete(ReviewModel).where(
                    ReviewModel.id == review_id,
                    ReviewModel.user_id == str(user_id),
                )
                result = await session.execute(stmt)
                await session.commit()
                if result.rowcount == 0:
                    return Err(AppError.NOT_FOUND)
            return Ok(None)
        except (SQLAlchemyError, ConnectionError, TimeoutError) as exc:
            logger.error("[ReviewRepo.delete_review] %s", exc, exc_info=True)
            return Err(AppError.UNAVAILABLE)

    async def get_average_rating(self, book_id: int) -> Result[float, AppError]:
        try:
            async with self._session_factory() as session:
                stmt = select(func.avg(ReviewModel.rating)).where(ReviewModel.book_id == book_id)
                result = await session.execute(stmt)
                avg = result.scalar() or 0.0
            return Ok(float(avg))
        except (SQLAlchemyError, ConnectionError, TimeoutError) as exc:
            logger.error("[ReviewRepo.get_average_rating] %s", exc, exc_info=True)
            return Err(AppError.UNAVAILABLE)

    async def get_total_count(self) -> Result[int, AppError]:
        try:
            async with self._session_factory() as session:
                stmt = select(func.count()).select_from(ReviewModel)
                result = await session.execute(stmt)
                count = result.scalar() or 0
            return Ok(count)
        except (SQLAlchemyError, ConnectionError, TimeoutError) as exc:
            logger.error("[ReviewRepo.get_total_count] %s", exc, exc_info=True)
            return Err(AppError.UNAVAILABLE)

    async def get_review_count(self, book_id: int) -> Result[int, AppError]:
        try:
            async with self._session_factory() as session:
                stmt = select(func.count()).select_from(ReviewModel).where(ReviewModel.book_id == book_id)
                result = await session.execute(stmt)
                count = result.scalar() or 0
            return Ok(count)
        except (SQLAlchemyError, ConnectionError, TimeoutError) as exc:
            logger.error("[ReviewRepo.get_review_count] %s", exc, exc_info=True)
            return Err(AppError.UNAVAILABLE)

    # ── Rating denormalization (Stage 5.8) ──────────────────────────────
    # The cached aggregate on books is the source of truth for book-detail
    # reads; the increment/decrement helpers are single atomic UPDATEs so a
    # concurrent reviewer never observes a torn average.

    async def get_book_rating_stats(self, book_id: int) -> Result[tuple[float, int], AppError]:
        try:
            async with self._session_factory() as session:
                stmt = select(BookModel.average_rating, BookModel.review_count).where(BookModel.id == book_id)
                result = await session.execute(stmt)
                row = result.first()
            if row is None:
                return Err(AppError.NOT_FOUND)
            return Ok((float(row.average_rating or 0.0), int(row.review_count or 0)))
        except (SQLAlchemyError, ConnectionError, TimeoutError) as exc:
            logger.error("[ReviewRepo.get_book_rating_stats] %s", exc, exc_info=True)
            return Err(AppError.UNAVAILABLE)

    async def increment_rating_stats(self, book_id: int, rating: int) -> Result[None, AppError]:
        try:
            async with self._session_factory() as session:
                stmt = (
                    update(BookModel)
                    .where(BookModel.id == book_id)
                    .values(
                        review_count=BookModel.review_count + 1,
                        average_rating=((BookModel.average_rating * BookModel.review_count) + rating)
                        / (BookModel.review_count + 1),
                    )
                )
                await session.execute(stmt)
                await session.commit()
            return Ok(None)
        except (SQLAlchemyError, ConnectionError, TimeoutError) as exc:
            logger.error("[ReviewRepo.increment_rating_stats] %s", exc, exc_info=True)
            return Err(AppError.UNAVAILABLE)

    async def decrement_rating_stats(self, book_id: int, rating: int) -> Result[None, AppError]:
        try:
            async with self._session_factory() as session:
                stmt = (
                    update(BookModel)
                    .where(BookModel.id == book_id)
                    .values(
                        review_count=func.greatest(BookModel.review_count - 1, 0),
                        average_rating=case(
                            (
                                BookModel.review_count > 1,
                                ((BookModel.average_rating * BookModel.review_count) - rating)
                                / (BookModel.review_count - 1),
                            ),
                            else_=0.0,
                        ),
                    )
                )
                await session.execute(stmt)
                await session.commit()
            return Ok(None)
        except (SQLAlchemyError, ConnectionError, TimeoutError) as exc:
            logger.error("[ReviewRepo.decrement_rating_stats] %s", exc, exc_info=True)
            return Err(AppError.UNAVAILABLE)

    async def mark_helpful(self, review_id: str, user_id: UserId) -> Result[int, AppError]:
        try:
            async with self._session_factory() as session:
                stmt = select(ReviewHelpfulModel).where(
                    ReviewHelpfulModel.review_id == review_id,
                    ReviewHelpfulModel.user_id == str(user_id),
                )
                result = await session.execute(stmt)
                if result.scalar_one_or_none() is not None:
                    return Err(AppError.CONFLICT)
                session.add(ReviewHelpfulModel(review_id=review_id, user_id=str(user_id)))
                await session.flush()
                stmt = select(ReviewModel).where(ReviewModel.id == review_id)
                review_result = await session.execute(stmt)
                model = review_result.scalar_one_or_none()
                if model is None:
                    return Err(AppError.NOT_FOUND)
                model.helpful_count = (model.helpful_count or 0) + 1
                await session.commit()
            return Ok(model.helpful_count)
        except IntegrityError as exc:
            # Composite PK (review_id, user_id) closes the check-then-insert
            # TOCTOU window for concurrent "mark helpful" calls.
            logger.info("[ReviewRepo.mark_helpful] already marked helpful: %s", exc)
            return Err(AppError.CONFLICT)
        except (SQLAlchemyError, ConnectionError, TimeoutError) as exc:
            logger.error("[ReviewRepo.mark_helpful] %s", exc, exc_info=True)
            return Err(AppError.UNAVAILABLE)

    async def has_user_reviewed(self, user_id: UserId, book_id: int) -> Result[bool, AppError]:
        try:
            async with self._session_factory() as session:
                stmt = (
                    select(func.count())
                    .select_from(ReviewModel)
                    .where(
                        ReviewModel.user_id == str(user_id),
                        ReviewModel.book_id == book_id,
                    )
                )
                result = await session.execute(stmt)
            return Ok(result.scalar() > 0)
        except (SQLAlchemyError, ConnectionError, TimeoutError) as exc:
            logger.error("[ReviewRepo.has_user_reviewed] %s", exc, exc_info=True)
            return Err(AppError.UNAVAILABLE)
