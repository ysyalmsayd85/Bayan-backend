from __future__ import annotations

import logging
from datetime import UTC, datetime

from sqlalchemy import func, select, update
from sqlalchemy.exc import SQLAlchemyError
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from application.ports.repositories.ingestion_job_repo import IngestionJobRepo
from infrastructure.database.ingestion_models import BookIngestionJobModel
from shared.errors import AppError
from shared.result import Err, Ok, Result

logger = logging.getLogger(__name__)


class SqlalchemyIngestionJobRepo(IngestionJobRepo):
    def __init__(self, session_factory: async_sessionmaker[AsyncSession]) -> None:
        self._session_factory = session_factory

    async def save_batch(
        self,
        jobs: list[dict],
    ) -> Result[list[dict], AppError]:
        try:
            async with self._session_factory() as session:
                now = datetime.now(UTC)
                models: list[BookIngestionJobModel] = []
                for job in jobs:
                    model = BookIngestionJobModel(
                        id=job["id"],
                        tenant_id=str(job.get("tenant_id") or "00000000000000000000000000000000"),
                        object_key=job["object_key"],
                        original_filename=job["original_filename"],
                        size_bytes=job["size_bytes"],
                        status=job["status"],
                        kind=job.get("kind", "file"),
                        parent_job_id=job.get("parent_job_id"),
                        classification_hint=job.get("classification_hint"),
                        error_detail=job.get("error_detail"),
                        created_at=now,
                        updated_at=now,
                    )
                    session.add(model)
                    models.append(model)
                await session.commit()

                result = [self._to_dict(m) for m in models]
            return Ok(result)
        except (SQLAlchemyError, ConnectionError, TimeoutError) as exc:
            logger.error("[IngestionJobRepo.save_batch] %s", exc, exc_info=True)
            return Err(AppError.INTERNAL)

    async def fetch_pending(
        self,
        limit: int = 10,
        kind: str = "file",
    ) -> Result[list[dict], AppError]:
        try:
            async with self._session_factory() as session:
                stmt = (
                    select(BookIngestionJobModel)
                    .where(BookIngestionJobModel.status == "pending")
                    .where(BookIngestionJobModel.kind == kind)
                    .order_by(BookIngestionJobModel.created_at.asc())
                    .limit(limit)
                )
                result = await session.execute(stmt)
                models = result.scalars().all()
            records = [self._to_dict(m) for m in models]
            return Ok(records)
        except (SQLAlchemyError, ConnectionError, TimeoutError) as exc:
            logger.error("[IngestionJobRepo.fetch_pending] %s", exc, exc_info=True)
            return Err(AppError.INTERNAL)

    async def claim_pending(
        self,
        limit: int = 10,
        kind: str = "file",
    ) -> Result[list[dict], AppError]:
        """Atomically claim pending jobs by marking them processing.

        Uses SELECT ... FOR UPDATE SKIP LOCKED so concurrent workers cannot
        claim the same rows.
        """
        try:
            async with self._session_factory() as session:
                stmt = (
                    select(BookIngestionJobModel)
                    .where(BookIngestionJobModel.status == "pending")
                    .where(BookIngestionJobModel.kind == kind)
                    .order_by(BookIngestionJobModel.created_at.asc())
                    .limit(limit)
                    .with_for_update(skip_locked=True)
                )
                result = await session.execute(stmt)
                models = list(result.scalars().all())
                now = datetime.now(UTC)
                for m in models:
                    m.status = "processing"
                    m.error_detail = None
                    m.updated_at = now
                await session.commit()
                for m in models:
                    await session.refresh(m)
            return Ok([self._to_dict(m) for m in models])
        except (SQLAlchemyError, ConnectionError, TimeoutError) as exc:
            logger.error("[IngestionJobRepo.claim_pending] %s", exc, exc_info=True)
            return Err(AppError.INTERNAL)

    @staticmethod
    def _to_dict(m: BookIngestionJobModel) -> dict:
        return {
            "id": m.id,
            "object_key": m.object_key,
            "original_filename": m.original_filename,
            "size_bytes": m.size_bytes,
            "status": m.status,
            "kind": m.kind,
            "parent_job_id": m.parent_job_id,
            "classification_hint": m.classification_hint,
            "extracted_title": m.extracted_title,
            "extracted_author": m.extracted_author,
            "category_id": m.category_id,
            "classification_confidence": m.classification_confidence,
            "book_id": m.book_id,
            "error_detail": m.error_detail,
            "created_at": m.created_at,
            "updated_at": m.updated_at,
            "tenant_id": m.tenant_id,
        }

    async def update_status(
        self,
        job_id: str,
        *,
        status: str,
        book_id: int | None = None,
        extracted_title: str | None = None,
        extracted_author: str | None = None,
        category_id: int | None = None,
        classification_confidence: float | None = None,
        error_detail: str | None = None,
    ) -> Result[None, AppError]:
        try:
            async with self._session_factory() as session:
                values: dict = {
                    "status": status,
                    "updated_at": datetime.now(UTC),
                }
                if book_id is not None:
                    values["book_id"] = book_id
                if extracted_title is not None:
                    values["extracted_title"] = extracted_title
                if extracted_author is not None:
                    values["extracted_author"] = extracted_author
                if category_id is not None:
                    values["category_id"] = category_id
                if classification_confidence is not None:
                    values["classification_confidence"] = classification_confidence
                if error_detail is not None:
                    values["error_detail"] = error_detail

                stmt = update(BookIngestionJobModel).where(BookIngestionJobModel.id == job_id).values(**values)
                await session.execute(stmt)
                await session.commit()
            return Ok(None)
        except (SQLAlchemyError, ConnectionError, TimeoutError) as exc:
            logger.error(
                "[IngestionJobRepo.update_status] job=%s status=%s: %s",
                job_id,
                status,
                exc,
                exc_info=True,
            )
            return Err(AppError.INTERNAL)

    async def get_by_id(self, job_id: str) -> Result[dict | None, AppError]:
        try:
            async with self._session_factory() as session:
                stmt = select(BookIngestionJobModel).where(
                    BookIngestionJobModel.id == job_id,
                )
                result = await session.execute(stmt)
                model = result.scalar_one_or_none()
            if model is None:
                return Ok(None)
            return Ok(
                {
                    "id": model.id,
                    "object_key": model.object_key,
                    "original_filename": model.original_filename,
                    "size_bytes": model.size_bytes,
                    "status": model.status,
                    "kind": model.kind,
                    "parent_job_id": model.parent_job_id,
                    "classification_hint": model.classification_hint,
                    "extracted_title": model.extracted_title,
                    "extracted_author": model.extracted_author,
                    "category_id": model.category_id,
                    "classification_confidence": model.classification_confidence,
                    "book_id": model.book_id,
                    "error_detail": model.error_detail,
                    "created_at": model.created_at,
                    "updated_at": model.updated_at,
                }
            )
        except (SQLAlchemyError, ConnectionError, TimeoutError) as exc:
            logger.error("[IngestionJobRepo.get_by_id] job=%s: %s", job_id, exc, exc_info=True)
            return Err(AppError.INTERNAL)

    async def list_jobs(
        self,
        *,
        status: str | None = None,
        page: int = 1,
        page_size: int = 20,
    ) -> Result[tuple[list[dict], int], AppError]:
        try:
            async with self._session_factory() as session:
                base_q = select(BookIngestionJobModel)
                count_q = select(func.count(BookIngestionJobModel.id))
                if status:
                    base_q = base_q.where(BookIngestionJobModel.status == status)
                    count_q = count_q.where(BookIngestionJobModel.status == status)

                total_result = await session.execute(count_q)
                total: int = total_result.scalar() or 0

                stmt = (
                    base_q.order_by(BookIngestionJobModel.created_at.desc())
                    .offset((page - 1) * page_size)
                    .limit(page_size)
                )
                result = await session.execute(stmt)
                models = result.scalars().all()

            records = [
                {
                    "id": m.id,
                    "object_key": m.object_key,
                    "original_filename": m.original_filename,
                    "size_bytes": m.size_bytes,
                    "status": m.status,
                    "kind": m.kind,
                    "parent_job_id": m.parent_job_id,
                    "classification_hint": m.classification_hint,
                    "extracted_title": m.extracted_title,
                    "extracted_author": m.extracted_author,
                    "category_id": m.category_id,
                    "classification_confidence": m.classification_confidence,
                    "book_id": m.book_id,
                    "error_detail": m.error_detail,
                    "created_at": m.created_at,
                    "updated_at": m.updated_at,
                }
                for m in models
            ]
            return Ok((records, total))
        except (SQLAlchemyError, ConnectionError, TimeoutError) as exc:
            logger.error("[IngestionJobRepo.list_jobs] %s", exc, exc_info=True)
            return Err(AppError.INTERNAL)

    async def update_metadata(
        self,
        job_id: str,
        *,
        title: str | None = None,
        author: str | None = None,
        category_id: int | None = None,
    ) -> Result[None, AppError]:
        try:
            async with self._session_factory() as session:
                values: dict[str, object] = {
                    "updated_at": datetime.now(UTC),
                }
                if title is not None:
                    values["extracted_title"] = title
                if author is not None:
                    values["extracted_author"] = author
                if category_id is not None:
                    values["category_id"] = category_id

                stmt = update(BookIngestionJobModel).where(BookIngestionJobModel.id == job_id).values(**values)
                await session.execute(stmt)
                await session.commit()
            return Ok(None)
        except (SQLAlchemyError, ConnectionError, TimeoutError) as exc:
            logger.error(
                "[IngestionJobRepo.update_metadata] job=%s: %s",
                job_id,
                exc,
                exc_info=True,
            )
            return Err(AppError.INTERNAL)

    async def delete(self, job_id: str) -> Result[None, AppError]:
        try:
            async with self._session_factory() as session:
                stmt = select(BookIngestionJobModel).where(
                    BookIngestionJobModel.id == job_id,
                )
                result = await session.execute(stmt)
                model = result.scalar_one_or_none()
                if model is not None:
                    await session.delete(model)
                    await session.commit()
            return Ok(None)
        except (SQLAlchemyError, ConnectionError, TimeoutError) as exc:
            logger.error("[IngestionJobRepo.delete] job=%s: %s", job_id, exc, exc_info=True)
            return Err(AppError.INTERNAL)

    async def get_child_counts(
        self,
        parent_job_id: str,
    ) -> Result[dict[str, int], AppError]:
        try:
            async with self._session_factory() as session:
                stmt = (
                    select(
                        BookIngestionJobModel.status,
                        func.count(BookIngestionJobModel.id),
                    )
                    .where(BookIngestionJobModel.parent_job_id == parent_job_id)
                    .group_by(BookIngestionJobModel.status)
                )
                result = await session.execute(stmt)
                counts: dict[str, int] = {}
                for status, count in result:
                    counts[status] = count
            return Ok(counts)
        except (SQLAlchemyError, ConnectionError, TimeoutError) as exc:
            logger.error(
                "[IngestionJobRepo.get_child_counts] parent=%s: %s",
                parent_job_id,
                exc,
                exc_info=True,
            )
            return Err(AppError.INTERNAL)
