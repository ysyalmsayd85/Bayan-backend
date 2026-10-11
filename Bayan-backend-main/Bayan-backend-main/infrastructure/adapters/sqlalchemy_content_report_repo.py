"""SQLAlchemy adapter for content reports."""

from __future__ import annotations

import logging

from sqlalchemy import func, select
from sqlalchemy.exc import IntegrityError, SQLAlchemyError
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from domain.entities.content_report import ContentReport
from infrastructure.database.compliance_models import ContentReportModel
from shared.errors import AppError
from shared.result import Err, Ok, Result
from shared.tenant_context import TenantContext

logger = logging.getLogger("bayan.compliance.content_report_repo")


class SqlalchemyContentReportRepo:
    def __init__(self, session_factory: async_sessionmaker[AsyncSession]) -> None:
        self._session_factory = session_factory

    async def create(self, report: ContentReport) -> Result[ContentReport, AppError]:
        try:
            tenant_id = TenantContext.get()
            async with self._session_factory() as session:
                model = ContentReportModel(
                    id=report.id,
                    book_id=report.book_id,
                    reporter_id=report.reporter_id,
                    reason=report.reason,
                    description=report.description,
                    status=report.status,
                    target_type=report.target_type,
                    target_id=report.target_id,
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
            logger.error("[ContentReportRepo.create] %s", exc, exc_info=True)
            return Err(AppError.UNAVAILABLE)

    async def get_by_id(self, report_id: str) -> Result[ContentReport, AppError]:
        try:
            async with self._session_factory() as session:
                stmt = select(ContentReportModel).where(ContentReportModel.id == report_id)
                tenant_id = TenantContext.get()
                if tenant_id is not None:
                    stmt = stmt.where(ContentReportModel.tenant_id == str(tenant_id))
                result = await session.execute(stmt)
                model = result.scalar_one_or_none()
            if model is None:
                return Err(AppError.NOT_FOUND)
            return Ok(self._to_entity(model))
        except (SQLAlchemyError, ConnectionError, TimeoutError) as exc:
            logger.error("[ContentReportRepo.get_by_id] %s", exc, exc_info=True)
            return Err(AppError.UNAVAILABLE)

    async def list_open(self, *, limit: int = 50, offset: int = 0) -> Result[list[ContentReport], AppError]:
        try:
            async with self._session_factory() as session:
                stmt = (
                    select(ContentReportModel)
                    .where(ContentReportModel.status == "open")
                    .order_by(ContentReportModel.created_at.desc())
                    .limit(limit)
                    .offset(offset)
                )
                tenant_id = TenantContext.get()
                if tenant_id is not None:
                    stmt = stmt.where(ContentReportModel.tenant_id == str(tenant_id))
                result = await session.execute(stmt)
                models = result.scalars().all()
            return Ok([self._to_entity(m) for m in models])
        except (SQLAlchemyError, ConnectionError, TimeoutError) as exc:
            logger.error("[ContentReportRepo.list_open] %s", exc, exc_info=True)
            return Err(AppError.UNAVAILABLE)

    async def update(self, report: ContentReport) -> Result[ContentReport, AppError]:
        try:
            async with self._session_factory() as session:
                stmt = select(ContentReportModel).where(ContentReportModel.id == report.id)
                tenant_id = TenantContext.get()
                if tenant_id is not None:
                    stmt = stmt.where(ContentReportModel.tenant_id == str(tenant_id))
                result = await session.execute(stmt)
                model = result.scalar_one_or_none()
                if model is None:
                    return Err(AppError.NOT_FOUND)
                model.status = report.status
                model.resolved_by = report.resolved_by
                model.resolution_note = report.resolution_note
                model.resolved_at = report.resolved_at
                await session.commit()
                await session.refresh(model)
            return Ok(self._to_entity(model))
        except (SQLAlchemyError, ConnectionError, TimeoutError) as exc:
            logger.error("[ContentReportRepo.update] %s", exc, exc_info=True)
            return Err(AppError.UNAVAILABLE)

    async def list_by_reporter(
        self, reporter_id: str, *, limit: int = 50, offset: int = 0
    ) -> Result[list[ContentReport], AppError]:
        try:
            async with self._session_factory() as session:
                stmt = (
                    select(ContentReportModel)
                    .where(ContentReportModel.reporter_id == reporter_id)
                    .order_by(ContentReportModel.created_at.desc())
                    .limit(limit)
                    .offset(offset)
                )
                tenant_id = TenantContext.get()
                if tenant_id is not None:
                    stmt = stmt.where(ContentReportModel.tenant_id == str(tenant_id))
                result = await session.execute(stmt)
                models = result.scalars().all()
            return Ok([self._to_entity(m) for m in models])
        except (SQLAlchemyError, ConnectionError, TimeoutError) as exc:
            logger.error("[ContentReportRepo.list_by_reporter] %s", exc, exc_info=True)
            return Err(AppError.UNAVAILABLE)

    async def count_by_book(self, book_id: int) -> Result[int, AppError]:
        try:
            async with self._session_factory() as session:
                stmt = (
                    select(func.count())
                    .select_from(ContentReportModel)
                    .where(
                        ContentReportModel.book_id == book_id,
                        ContentReportModel.status == "open",
                    )
                )
                tenant_id = TenantContext.get()
                if tenant_id is not None:
                    stmt = stmt.where(ContentReportModel.tenant_id == str(tenant_id))
                result = await session.execute(stmt)
                count = result.scalar() or 0
            return Ok(int(count))
        except (SQLAlchemyError, ConnectionError, TimeoutError) as exc:
            logger.error("[ContentReportRepo.count_by_book] %s", exc, exc_info=True)
            return Err(AppError.UNAVAILABLE)

    @staticmethod
    def _to_entity(model: ContentReportModel) -> ContentReport:
        return ContentReport(
            id=model.id,
            book_id=model.book_id,
            reporter_id=model.reporter_id,
            reason=model.reason,
            description=model.description,
            status=model.status,
            resolved_by=model.resolved_by,
            resolution_note=model.resolution_note,
            created_at=model.created_at,
            resolved_at=model.resolved_at,
            target_type=model.target_type,
            target_id=model.target_id,
        )
