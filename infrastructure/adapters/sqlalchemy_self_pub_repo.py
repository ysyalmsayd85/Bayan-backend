"""SQLAlchemy adapter for self-publishing submissions."""

from __future__ import annotations

import logging

from sqlalchemy import select
from sqlalchemy.exc import IntegrityError, SQLAlchemyError
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from domain.entities.self_pub_submission import SelfPubSubmission
from infrastructure.database.compliance_models import SelfPubSubmissionModel
from shared.errors import AppError
from shared.ids import UserId
from shared.result import Err, Ok, Result
from shared.tenant_context import TenantContext

logger = logging.getLogger("bayan.compliance.self_pub_repo")


class SqlalchemySelfPubRepo:
    def __init__(self, session_factory: async_sessionmaker[AsyncSession]) -> None:
        self._session_factory = session_factory

    async def create(self, submission: SelfPubSubmission) -> Result[SelfPubSubmission, AppError]:
        try:
            tenant_id = TenantContext.get()
            async with self._session_factory() as session:
                model = SelfPubSubmissionModel(
                    id=submission.id,
                    user_id=submission.user_id,
                    title=submission.title,
                    author=submission.author,
                    description=submission.description,
                    tags=submission.tags,
                    category_id=submission.category_id,
                    file_url=submission.file_url,
                    file_size_mb=submission.file_size_mb,
                    license_type=submission.license_type,
                    license_url=submission.license_url,
                    status=submission.status,
                )
                if tenant_id is not None:
                    model.tenant_id = str(tenant_id)
                session.add(model)
                await session.commit()
                await session.refresh(model)
            return Ok(self._to_entity(model))
        except IntegrityError:
            return Err(AppError.CONFLICT)
        except (SQLAlchemyError, ConnectionError, TimeoutError) as exc:
            logger.error("[SelfPubRepo.create] %s", exc, exc_info=True)
            return Err(AppError.UNAVAILABLE)

    async def get_by_id(self, submission_id: str) -> Result[SelfPubSubmission, AppError]:
        try:
            async with self._session_factory() as session:
                stmt = select(SelfPubSubmissionModel).where(
                    SelfPubSubmissionModel.id == submission_id,
                )
                tenant_id = TenantContext.get()
                if tenant_id is not None:
                    stmt = stmt.where(SelfPubSubmissionModel.tenant_id == str(tenant_id))
                result = await session.execute(stmt)
                model = result.scalar_one_or_none()
            if model is None:
                return Err(AppError.NOT_FOUND)
            return Ok(self._to_entity(model))
        except (SQLAlchemyError, ConnectionError, TimeoutError) as exc:
            logger.error("[SelfPubRepo.get_by_id] %s", exc, exc_info=True)
            return Err(AppError.UNAVAILABLE)

    async def list_by_user(
        self,
        user_id: UserId,
        *,
        limit: int = 50,
        offset: int = 0,
    ) -> Result[list[SelfPubSubmission], AppError]:
        try:
            async with self._session_factory() as session:
                stmt = (
                    select(SelfPubSubmissionModel)
                    .where(SelfPubSubmissionModel.user_id == str(user_id))
                    .order_by(SelfPubSubmissionModel.created_at.desc())
                    .limit(limit)
                    .offset(offset)
                )
                tenant_id = TenantContext.get()
                if tenant_id is not None:
                    stmt = stmt.where(SelfPubSubmissionModel.tenant_id == str(tenant_id))
                result = await session.execute(stmt)
                models = result.scalars().all()
            return Ok([self._to_entity(m) for m in models])
        except (SQLAlchemyError, ConnectionError, TimeoutError) as exc:
            logger.error("[SelfPubRepo.list_by_user] %s", exc, exc_info=True)
            return Err(AppError.UNAVAILABLE)

    async def list_pending(self, *, limit: int = 50, offset: int = 0) -> Result[list[SelfPubSubmission], AppError]:
        try:
            async with self._session_factory() as session:
                stmt = (
                    select(SelfPubSubmissionModel)
                    .where(SelfPubSubmissionModel.status == "pending")
                    .order_by(SelfPubSubmissionModel.created_at.asc())
                    .limit(limit)
                    .offset(offset)
                )
                tenant_id = TenantContext.get()
                if tenant_id is not None:
                    stmt = stmt.where(SelfPubSubmissionModel.tenant_id == str(tenant_id))
                result = await session.execute(stmt)
                models = result.scalars().all()
            return Ok([self._to_entity(m) for m in models])
        except (SQLAlchemyError, ConnectionError, TimeoutError) as exc:
            logger.error("[SelfPubRepo.list_pending] %s", exc, exc_info=True)
            return Err(AppError.UNAVAILABLE)

    async def update(self, submission: SelfPubSubmission) -> Result[SelfPubSubmission, AppError]:
        try:
            async with self._session_factory() as session:
                stmt = select(SelfPubSubmissionModel).where(
                    SelfPubSubmissionModel.id == submission.id,
                )
                tenant_id = TenantContext.get()
                if tenant_id is not None:
                    stmt = stmt.where(SelfPubSubmissionModel.tenant_id == str(tenant_id))
                result = await session.execute(stmt)
                model = result.scalar_one_or_none()
                if model is None:
                    return Err(AppError.NOT_FOUND)
                model.status = submission.status
                model.reviewed_by = submission.reviewed_by
                model.review_note = submission.review_note
                model.book_id = submission.book_id
                model.reviewed_at = submission.reviewed_at
                await session.commit()
                await session.refresh(model)
            return Ok(self._to_entity(model))
        except (SQLAlchemyError, ConnectionError, TimeoutError) as exc:
            logger.error("[SelfPubRepo.update] %s", exc, exc_info=True)
            return Err(AppError.UNAVAILABLE)

    @staticmethod
    def _to_entity(model: SelfPubSubmissionModel) -> SelfPubSubmission:
        return SelfPubSubmission(
            id=model.id,
            user_id=model.user_id,
            title=model.title,
            author=model.author,
            description=model.description,
            tags=model.tags,
            category_id=model.category_id,
            file_url=model.file_url,
            file_size_mb=model.file_size_mb,
            license_type=model.license_type,
            license_url=model.license_url,
            status=model.status,
            reviewed_by=model.reviewed_by,
            review_note=model.review_note,
            book_id=model.book_id,
            created_at=model.created_at,
            reviewed_at=model.reviewed_at,
        )
