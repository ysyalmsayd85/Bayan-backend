from __future__ import annotations

import logging
import uuid
from datetime import UTC, datetime, timedelta
from typing import TYPE_CHECKING, cast

from sqlalchemy import delete, func, select, update
from sqlalchemy.exc import SQLAlchemyError
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from application.dto.vocabulary_dto import (
    SrsAnswer,
    SrsStateDTO,
    VocabularyStatsDTO,
    VocabularyWordDTO,
    parse_srs_answer,
)
from application.ports.repositories.vocabulary_repo import VocabularyRepo
from infrastructure.database.vocabulary_models import VocabularyReviewModel, VocabularyWordModel
from shared.errors import AppError
from shared.ids import UserId
from shared.result import Err, Ok, Result

if TYPE_CHECKING:
    from sqlalchemy.engine import CursorResult

logger = logging.getLogger(__name__)

_EXCLUDED_FROM_DUE = ("new", "mastered")

_SORT_COLUMNS = {
    "updated_at": (VocabularyWordModel.updated_at, False),
    "created_at": (VocabularyWordModel.created_at, False),
    "word": (VocabularyWordModel.word, True),
    "alpha": (VocabularyWordModel.word, True),
    "next_review_at": (VocabularyWordModel.next_review_at, True),
    "next_review": (VocabularyWordModel.next_review_at, True),
    "due": (VocabularyWordModel.next_review_at, True),
    "difficulty": (VocabularyWordModel.difficulty, False),
}


def _model_to_dto(model: VocabularyWordModel) -> VocabularyWordDTO:
    return VocabularyWordDTO(
        id=model.id,
        user_id=UserId(model.user_id),
        word=model.word,
        translation=model.translation,
        source_language=model.source_language,
        target_language=model.target_language,
        book_id=model.book_id,
        book_title=model.book_title,
        sentence=model.sentence,
        paragraph_index=model.paragraph_index,
        page=model.page,
        anchor=model.anchor,
        chapter_title=model.chapter_title,
        phonetic=model.phonetic,
        part_of_speech=model.part_of_speech,
        audio_urls=model.audio_urls,
        status=model.status,
        difficulty=model.difficulty,
        srs=SrsStateDTO(
            ease_factor=model.ease_factor,
            interval=model.interval,
            repetitions=model.repetitions,
            next_review=model.next_review_at,
            last_review=model.last_review_at,
            last_answer=parse_srs_answer(model.last_answer),
        ),
        created_at=model.created_at,
        updated_at=model.updated_at,
        review_count=model.review_count,
        correct_count=model.correct_count,
    )


class SqlalchemyVocabularyRepo(VocabularyRepo):
    def __init__(self, session_factory: async_sessionmaker[AsyncSession]) -> None:
        self._session_factory = session_factory

    # ── Writes ────────────────────────────────────────────────────────────

    async def create_word(self, word: VocabularyWordDTO) -> Result[VocabularyWordDTO, AppError]:
        try:
            async with self._session_factory() as session:
                model = VocabularyWordModel(
                    id=word.id,
                    user_id=str(word.user_id),
                    word=word.word,
                    translation=word.translation,
                    source_language=word.source_language,
                    target_language=word.target_language,
                    book_id=word.book_id if word.book_id else None,
                    book_title=word.book_title,
                    sentence=word.sentence,
                    paragraph_index=word.paragraph_index,
                    page=word.page,
                    anchor=word.anchor,
                    chapter_title=word.chapter_title,
                    phonetic=word.phonetic,
                    part_of_speech=word.part_of_speech,
                    audio_urls=word.audio_urls,
                    status=word.status,
                    difficulty=word.difficulty,
                    ease_factor=word.srs.ease_factor,
                    interval=word.srs.interval,
                    repetitions=word.srs.repetitions,
                    next_review_at=word.srs.next_review,
                    last_review_at=word.srs.last_review,
                    last_answer=word.srs.last_answer,
                    review_count=word.review_count,
                    correct_count=word.correct_count,
                )
                session.add(model)
                await session.commit()
            return Ok(word)
        except (SQLAlchemyError, ConnectionError, TimeoutError) as exc:
            logger.error("[VocabularyRepo.create_word] %s", exc, exc_info=True)
            return Err(AppError.UNAVAILABLE)

    # ── Reads ─────────────────────────────────────────────────────────────

    async def get_word(
        self,
        user_id: UserId,
        word_id: str,
    ) -> Result[VocabularyWordDTO | None, AppError]:
        try:
            async with self._session_factory() as session:
                stmt = select(VocabularyWordModel).where(
                    VocabularyWordModel.user_id == str(user_id),
                    VocabularyWordModel.id == word_id,
                )
                result = await session.execute(stmt)
                model = result.scalar_one_or_none()
            return Ok(_model_to_dto(model) if model is not None else None)
        except (SQLAlchemyError, ConnectionError, TimeoutError) as exc:
            logger.error("[VocabularyRepo.get_word] %s", exc, exc_info=True)
            return Err(AppError.UNAVAILABLE)

    async def find_word(
        self,
        user_id: UserId,
        word: str,
        source_language: str,
    ) -> Result[VocabularyWordDTO | None, AppError]:
        try:
            async with self._session_factory() as session:
                stmt = (
                    select(VocabularyWordModel)
                    .where(
                        VocabularyWordModel.user_id == str(user_id),
                        func.lower(VocabularyWordModel.word) == word.strip().lower(),
                        VocabularyWordModel.source_language == source_language,
                    )
                    .order_by(VocabularyWordModel.updated_at.desc())
                    .limit(1)
                )
                result = await session.execute(stmt)
                model = result.scalar_one_or_none()
            return Ok(_model_to_dto(model) if model is not None else None)
        except (SQLAlchemyError, ConnectionError, TimeoutError) as exc:
            logger.error("[VocabularyRepo.find_word] %s", exc, exc_info=True)
            return Err(AppError.UNAVAILABLE)

    async def list_words(
        self,
        user_id: UserId,
        *,
        status: str | None = None,
        book_id: int | None = None,
        language: str | None = None,
        search: str | None = None,
        sort: str = "updated_at",
        page: int = 1,
        limit: int = 20,
    ) -> Result[tuple[list[VocabularyWordDTO], int], AppError]:
        try:
            async with self._session_factory() as session:
                base = [VocabularyWordModel.user_id == str(user_id)]
                if status:
                    base.append(VocabularyWordModel.status == status)
                if book_id is not None:
                    base.append(VocabularyWordModel.book_id == book_id)
                if language:
                    base.append(VocabularyWordModel.source_language == language)
                if search:
                    pattern = f"%{search.lower()}%"
                    base.append(
                        func.lower(VocabularyWordModel.word).like(pattern)
                        | func.lower(VocabularyWordModel.translation).like(pattern)
                    )

                count_stmt = select(func.count()).select_from(VocabularyWordModel).where(*base)
                total = (await session.execute(count_stmt)).scalar_one()

                sort_col, sort_asc = _SORT_COLUMNS.get(sort, (VocabularyWordModel.updated_at, False))
                stmt = (
                    select(VocabularyWordModel)
                    .where(*base)
                    .order_by(sort_col.asc() if sort_asc else sort_col.desc())
                    .offset((max(page, 1) - 1) * max(limit, 1))
                    .limit(max(limit, 1))
                )
                models = (await session.execute(stmt)).scalars().all()
            return Ok(([_model_to_dto(m) for m in models], total))
        except (SQLAlchemyError, ConnectionError, TimeoutError) as exc:
            logger.error("[VocabularyRepo.list_words] %s", exc, exc_info=True)
            return Err(AppError.UNAVAILABLE)

    async def update_word(
        self,
        user_id: UserId,
        word_id: str,
        fields: dict,
    ) -> Result[VocabularyWordDTO | None, AppError]:
        try:
            async with self._session_factory() as session:
                safe = {k: v for k, v in fields.items() if hasattr(VocabularyWordModel, k)}
                stmt = (
                    update(VocabularyWordModel)
                    .where(
                        VocabularyWordModel.user_id == str(user_id),
                        VocabularyWordModel.id == word_id,
                    )
                    .values(**safe)
                    .execution_options(synchronize_session=False)
                )
                await session.execute(stmt)
                await session.commit()

                select_stmt = select(VocabularyWordModel).where(
                    VocabularyWordModel.user_id == str(user_id),
                    VocabularyWordModel.id == word_id,
                )
                result = await session.execute(select_stmt)
                model = result.scalar_one_or_none()
            return Ok(_model_to_dto(model) if model is not None else None)
        except (SQLAlchemyError, ConnectionError, TimeoutError) as exc:
            logger.error("[VocabularyRepo.update_word] %s", exc, exc_info=True)
            return Err(AppError.UNAVAILABLE)

    async def delete_word(self, user_id: UserId, word_id: str) -> Result[int, AppError]:
        try:
            async with self._session_factory() as session:
                stmt = delete(VocabularyWordModel).where(
                    VocabularyWordModel.user_id == str(user_id),
                    VocabularyWordModel.id == word_id,
                )
                result = cast("CursorResult", await session.execute(stmt))
                await session.commit()
            return Ok(result.rowcount)
        except (SQLAlchemyError, ConnectionError, TimeoutError) as exc:
            logger.error("[VocabularyRepo.delete_word] %s", exc, exc_info=True)
            return Err(AppError.UNAVAILABLE)

    # ── Stats ─────────────────────────────────────────────────────────────

    async def get_stats(self, user_id: UserId) -> Result[VocabularyStatsDTO, AppError]:
        try:
            now = datetime.now(tz=UTC)
            async with self._session_factory() as session:
                uid = str(user_id)
                total = (
                    await session.execute(
                        select(func.count()).select_from(VocabularyWordModel).where(VocabularyWordModel.user_id == uid)
                    )
                ).scalar_one()
                new_ct = (
                    await session.execute(
                        select(func.count())
                        .select_from(VocabularyWordModel)
                        .where(VocabularyWordModel.user_id == uid, VocabularyWordModel.status == "new")
                    )
                ).scalar_one()
                learned = (
                    await session.execute(
                        select(func.count())
                        .select_from(VocabularyWordModel)
                        .where(VocabularyWordModel.user_id == uid, VocabularyWordModel.status == "learning")
                    )
                ).scalar_one()
                difficult = (
                    await session.execute(
                        select(func.count())
                        .select_from(VocabularyWordModel)
                        .where(VocabularyWordModel.user_id == uid, VocabularyWordModel.status == "difficult")
                    )
                ).scalar_one()
                mastered = (
                    await session.execute(
                        select(func.count())
                        .select_from(VocabularyWordModel)
                        .where(VocabularyWordModel.user_id == uid, VocabularyWordModel.status == "mastered")
                    )
                ).scalar_one()
                due = (
                    await session.execute(
                        select(func.count())
                        .select_from(VocabularyWordModel)
                        .where(
                            VocabularyWordModel.user_id == uid,
                            VocabularyWordModel.status.notin_(_EXCLUDED_FROM_DUE),
                            VocabularyWordModel.next_review_at <= now,
                        )
                    )
                ).scalar_one()

                start_of_day = now.replace(hour=0, minute=0, second=0, microsecond=0)
                reviewed_today = (
                    await session.execute(
                        select(func.count())
                        .select_from(VocabularyReviewModel)
                        .where(
                            VocabularyReviewModel.user_id == uid,
                            VocabularyReviewModel.reviewed_at >= start_of_day,
                        )
                    )
                ).scalar_one()

                streak = await self._current_streak(session, uid, now)
            return Ok(
                VocabularyStatsDTO(
                    total=total,
                    new=new_ct,
                    learning=learned,
                    due=due,
                    difficult=difficult,
                    mastered=mastered,
                    reviewed_today=reviewed_today,
                    streak=streak,
                )
            )
        except (SQLAlchemyError, ConnectionError, TimeoutError) as exc:
            logger.error("[VocabularyRepo.get_stats] %s", exc, exc_info=True)
            return Err(AppError.UNAVAILABLE)

    async def _current_streak(self, session: AsyncSession, uid: str, now: datetime) -> int:
        """Count consecutive days (ending today) with at least one review."""
        try:
            since = (now - timedelta(days=60)).replace(hour=0, minute=0, second=0, microsecond=0)
            stmt = (
                select(func.date(VocabularyReviewModel.reviewed_at))
                .where(
                    VocabularyReviewModel.user_id == uid,
                    VocabularyReviewModel.reviewed_at >= since,
                )
                .distinct()
                .order_by(func.date(VocabularyReviewModel.reviewed_at).desc())
            )
            rows = list((await session.execute(stmt)).scalars().all())
            if not rows:
                return 0

            # If there is no review today, the streak is measured from yesterday.
            start = now.date()
            if rows[0] != start and rows[0] != start - timedelta(days=1):
                return 0
            if rows[0] == start - timedelta(days=1):
                start = start - timedelta(days=1)

            streak = 0
            expected = start
            for row in rows:
                if row == expected:
                    streak += 1
                    expected = expected - timedelta(days=1)
                else:
                    break
            return streak
        except SQLAlchemyError as exc:  # pragma: no cover — reporting nicety only
            logger.warning("[VocabularyRepo._current_streak] %s", exc)
            return 0

    # ── SRS review flow ────────────────────────────────────────────────────

    async def get_due_words(
        self,
        user_id: UserId,
        limit: int = 20,
    ) -> Result[list[VocabularyWordDTO], AppError]:
        try:
            now = datetime.now(tz=UTC)
            uid = str(user_id)
            async with self._session_factory() as session:
                # Prioritise words whose review time has passed longest ago.
                stmt = (
                    select(VocabularyWordModel)
                    .where(
                        VocabularyWordModel.user_id == uid,
                        VocabularyWordModel.status.notin_(_EXCLUDED_FROM_DUE),
                        VocabularyWordModel.next_review_at <= now,
                    )
                    .order_by(VocabularyWordModel.next_review_at.asc())
                    .limit(limit)
                )
                models = (await session.execute(stmt)).scalars().all()
            return Ok([_model_to_dto(m) for m in models])
        except (SQLAlchemyError, ConnectionError, TimeoutError) as exc:
            logger.error("[VocabularyRepo.get_due_words] %s", exc, exc_info=True)
            return Err(AppError.UNAVAILABLE)

    async def add_review(
        self,
        user_id: UserId,
        word_id: str,
        quality: SrsAnswer,
        reviewed_at: datetime | None,
    ) -> Result[None, AppError]:
        try:
            async with self._session_factory() as session:
                model = VocabularyReviewModel(
                    id=str(uuid.uuid4()),
                    user_id=str(user_id),
                    word_id=word_id,
                    quality=quality,
                    reviewed_at=reviewed_at,
                )
                session.add(model)
                await session.commit()
            return Ok(None)
        except (SQLAlchemyError, ConnectionError, TimeoutError) as exc:
            logger.error("[VocabularyRepo.add_review] %s", exc, exc_info=True)
            return Err(AppError.UNAVAILABLE)

    async def import_words(
        self,
        user_id: UserId,
        words: list[VocabularyWordDTO],
    ) -> Result[int, AppError]:
        try:
            inserted = 0
            async with self._session_factory() as session:
                rows = (
                    await session.execute(
                        select(
                            func.lower(VocabularyWordModel.word),
                            VocabularyWordModel.source_language,
                        ).where(VocabularyWordModel.user_id == str(user_id))
                    )
                ).all()
                existing: set[tuple[str, str]] = {(str(row[0]), str(row[1])) for row in rows}
                for word in words:
                    key = (word.word.lower().strip(), word.source_language)
                    if key in existing:
                        continue
                    model = VocabularyWordModel(
                        id=word.id,
                        user_id=str(word.user_id),
                        word=word.word,
                        translation=word.translation,
                        source_language=word.source_language,
                        target_language=word.target_language,
                        sentence=word.sentence,
                        phonetic=word.phonetic,
                        part_of_speech=word.part_of_speech,
                        status=word.status,
                        difficulty=word.difficulty,
                        ease_factor=word.srs.ease_factor,
                        interval=word.srs.interval,
                        repetitions=word.srs.repetitions,
                        next_review_at=word.srs.next_review,
                        last_review_at=word.srs.last_review,
                        last_answer=word.srs.last_answer,
                    )
                    session.add(model)
                    inserted += 1
                    existing.add(key)
                await session.commit()
            return Ok(inserted)
        except (SQLAlchemyError, ConnectionError, TimeoutError) as exc:
            logger.error("[VocabularyRepo.import_words] %s", exc, exc_info=True)
            return Err(AppError.UNAVAILABLE)
