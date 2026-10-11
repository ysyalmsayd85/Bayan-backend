from __future__ import annotations

import logging
from datetime import UTC, datetime

from sqlalchemy import select, update
from sqlalchemy.dialects.postgresql import insert as pg_insert
from sqlalchemy.exc import SQLAlchemyError
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from application.ports.repositories.offline_repo import OfflineRepo
from domain.entities.offline_download import DOWNLOAD_STATUS_ACTIVE, DOWNLOAD_STATUS_REMOVED, OfflineDownload
from infrastructure.database.offline_models import OfflineDownloadModel
from shared.errors import AppError
from shared.ids import UserId
from shared.result import Err, Ok, Result
from shared.tenant_context import TenantContext

logger = logging.getLogger(__name__)

DEFAULT_TENANT = "00000000000000000000000000000000"


def _to_entity(model: OfflineDownloadModel) -> OfflineDownload:
    return OfflineDownload(
        id=int(model.id),
        user_id=UserId(model.user_id),
        book_id=int(model.book_id),
        device_id=model.device_id,
        status=model.status,
        file_url=model.file_url,
        book_hash=model.book_hash,
        file_size_bytes=int(model.file_size_bytes),
        downloaded_at=model.downloaded_at,
        last_opened_at=model.last_opened_at,
        updated_at=model.updated_at,
    )


class SqlalchemyOfflineRepo(OfflineRepo):
    def __init__(self, session_factory: async_sessionmaker[AsyncSession]) -> None:
        self._session_factory = session_factory

    async def save(self, download: OfflineDownload) -> Result[OfflineDownload, AppError]:
        try:
            now = datetime.now(UTC)
            tenant_id = TenantContext.get()
            tenant_id_str = str(tenant_id) if tenant_id is not None else DEFAULT_TENANT
            async with self._session_factory() as session:
                stmt = (
                    pg_insert(OfflineDownloadModel)
                    .values(
                        user_id=str(download.user_id),
                        book_id=download.book_id,
                        device_id=download.device_id,
                        tenant_id=tenant_id_str,
                        status=DOWNLOAD_STATUS_ACTIVE,
                        file_url=download.file_url,
                        book_hash=download.book_hash,
                        file_size_bytes=download.file_size_bytes,
                        downloaded_at=now,
                        last_opened_at=download.last_opened_at,
                        updated_at=now,
                    )
                    .on_conflict_do_update(
                        index_elements=["tenant_id", "user_id", "book_id", "device_id"],
                        set_={
                            "status": DOWNLOAD_STATUS_ACTIVE,
                            "file_url": download.file_url,
                            "book_hash": download.book_hash,
                            "file_size_bytes": download.file_size_bytes,
                            "downloaded_at": now,
                            "updated_at": now,
                        },
                    )
                    .returning(OfflineDownloadModel)
                )
                result = await session.execute(stmt)
                row = result.scalar_one()
                await session.commit()
            return Ok(_to_entity(row))
        except (SQLAlchemyError, ConnectionError, TimeoutError) as exc:
            logger.error("[OfflineRepo.save] %s", exc, exc_info=True)
            return Err(AppError.UNAVAILABLE)

    async def get(self, user_id: UserId, book_id: int, device_id: str) -> Result[OfflineDownload | None, AppError]:
        try:
            async with self._session_factory() as session:
                stmt = select(OfflineDownloadModel).where(
                    OfflineDownloadModel.user_id == str(user_id),
                    OfflineDownloadModel.book_id == book_id,
                    OfflineDownloadModel.device_id == device_id,
                )
                tenant_id = TenantContext.get()
                if tenant_id is not None:
                    stmt = stmt.where(OfflineDownloadModel.tenant_id == str(tenant_id))
                result = await session.execute(stmt)
                model = result.scalar_one_or_none()
            if model is None:
                return Ok(None)
            return Ok(_to_entity(model))
        except (SQLAlchemyError, ConnectionError, TimeoutError) as exc:
            logger.error("[OfflineRepo.get] %s", exc, exc_info=True)
            return Err(AppError.UNAVAILABLE)

    async def list_active(
        self, user_id: UserId, device_id: str | None = None
    ) -> Result[list[OfflineDownload], AppError]:
        try:
            async with self._session_factory() as session:
                stmt = select(OfflineDownloadModel).where(
                    OfflineDownloadModel.user_id == str(user_id),
                    OfflineDownloadModel.status == DOWNLOAD_STATUS_ACTIVE,
                )
                if device_id is not None:
                    stmt = stmt.where(OfflineDownloadModel.device_id == device_id)
                tenant_id = TenantContext.get()
                if tenant_id is not None:
                    stmt = stmt.where(OfflineDownloadModel.tenant_id == str(tenant_id))
                stmt = stmt.order_by(OfflineDownloadModel.downloaded_at.desc())
                result = await session.execute(stmt)
                models = result.scalars().all()
            return Ok([_to_entity(m) for m in models])
        except (SQLAlchemyError, ConnectionError, TimeoutError) as exc:
            logger.error("[OfflineRepo.list_active] %s", exc, exc_info=True)
            return Err(AppError.UNAVAILABLE)

    async def list_changes_since(
        self, user_id: UserId, device_id: str, since: datetime
    ) -> Result[list[OfflineDownload], AppError]:
        try:
            async with self._session_factory() as session:
                stmt = (
                    select(OfflineDownloadModel)
                    .where(
                        OfflineDownloadModel.user_id == str(user_id),
                        OfflineDownloadModel.device_id == device_id,
                        OfflineDownloadModel.updated_at > since,
                    )
                    .order_by(OfflineDownloadModel.updated_at.asc())
                )
                tenant_id = TenantContext.get()
                if tenant_id is not None:
                    stmt = stmt.where(OfflineDownloadModel.tenant_id == str(tenant_id))
                result = await session.execute(stmt)
                models = result.scalars().all()
            return Ok([_to_entity(m) for m in models])
        except (SQLAlchemyError, ConnectionError, TimeoutError) as exc:
            logger.error("[OfflineRepo.list_changes_since] %s", exc, exc_info=True)
            return Err(AppError.UNAVAILABLE)

    async def remove(self, user_id: UserId, book_id: int, device_id: str) -> Result[None, AppError]:
        try:
            tenant_id = TenantContext.get()
            tenant_id_str = str(tenant_id) if tenant_id is not None else None
            async with self._session_factory() as session:
                stmt = (
                    update(OfflineDownloadModel)
                    .where(
                        OfflineDownloadModel.user_id == str(user_id),
                        OfflineDownloadModel.book_id == book_id,
                        OfflineDownloadModel.device_id == device_id,
                    )
                    .values(status=DOWNLOAD_STATUS_REMOVED, updated_at=datetime.now(UTC))
                )
                if tenant_id_str is not None:
                    stmt = stmt.where(OfflineDownloadModel.tenant_id == tenant_id_str)
                await session.execute(stmt)
                await session.commit()
            return Ok(None)
        except (SQLAlchemyError, ConnectionError, TimeoutError) as exc:
            logger.error("[OfflineRepo.remove] %s", exc, exc_info=True)
            return Err(AppError.UNAVAILABLE)

    async def touch_opened(self, user_id: UserId, book_id: int, device_id: str) -> Result[None, AppError]:
        try:
            tenant_id = TenantContext.get()
            tenant_id_str = str(tenant_id) if tenant_id is not None else None
            async with self._session_factory() as session:
                stmt = (
                    update(OfflineDownloadModel)
                    .where(
                        OfflineDownloadModel.user_id == str(user_id),
                        OfflineDownloadModel.book_id == book_id,
                        OfflineDownloadModel.device_id == device_id,
                        OfflineDownloadModel.status == DOWNLOAD_STATUS_ACTIVE,
                    )
                    .values(last_opened_at=datetime.now(UTC), updated_at=datetime.now(UTC))
                )
                if tenant_id_str is not None:
                    stmt = stmt.where(OfflineDownloadModel.tenant_id == tenant_id_str)
                result = await session.execute(stmt)
                await session.commit()
                if result.rowcount == 0:
                    return Err(AppError.NOT_FOUND)
            return Ok(None)
        except (SQLAlchemyError, ConnectionError, TimeoutError) as exc:
            logger.error("[OfflineRepo.touch_opened] %s", exc, exc_info=True)
            return Err(AppError.UNAVAILABLE)
