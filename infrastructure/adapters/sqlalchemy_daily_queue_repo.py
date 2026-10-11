"""SQLAlchemy adapter for DailyQueueRepo port.

SAAS TRANSFORMATION — Phase 1, S8
─────────────────────────────────
Replaces ``PostgresDailyQueueRepo``.  Uses ORM models for CRUD and
``text()`` for PostgreSQL-specific locking queries (``FOR UPDATE
SKIP LOCKED``, ``UPDATE … RETURNING``).
"""

from __future__ import annotations

import logging

from prometheus_client import Gauge
from sqlalchemy import text
from sqlalchemy.exc import SQLAlchemyError
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from application.ports.repositories.daily_queue_repo import DailyQueueRepo
from domain.entities.book_request import RequestStatus
from domain.entities.daily_queue_item import DailyQueueItem
from infrastructure.database.orm_models import DailyQueueModel
from shared.errors import AppError
from shared.ids import BookId, QueueId
from shared.result import Err, Ok, Result
from shared.tenant_context import TenantContext

logger = logging.getLogger(__name__)

_QUEUE_DEPTH = Gauge(
    "bayan_queue_depth",
    "Current number of items in the daily_download_queue",
    labelnames=["status"],
)

_NOTIFICATION_OUTBOX_DEPTH = Gauge(
    "bayan_notification_outbox_depth",
    "Current number of pending notifications in the outbox",
    labelnames=["status"],
)

_MAX_BATCH_LIMIT: int = 100
_NOTIFY_CHANNEL: str = "new_queue_item"

_CLAIM_BATCH_SQL = """
    UPDATE daily_download_queue
    SET status = 'processing'
    WHERE id IN (
        SELECT id
        FROM daily_download_queue
        WHERE status = 'queued'
          {tenant_filter}
        ORDER BY added_date ASC, id ASC
        LIMIT :limit
        FOR UPDATE SKIP LOCKED
    )
    RETURNING id, book_id, source, status, title, author, tenant_id
"""

_MARK_STATUS_SQL = """
    UPDATE daily_download_queue
    SET status = :status
    WHERE id = :qid
      AND status NOT IN ('fulfilled', 'rejected')
      {tenant_filter}
"""

_INCREMENT_RETRIES_SQL = """
    UPDATE daily_download_queue
    SET retries = retries + 1
    WHERE id = :qid
      {tenant_filter}
    RETURNING retries
"""

_EXISTS_SQL = """
    SELECT status FROM daily_download_queue WHERE id = :qid
      {tenant_filter}
"""


def _model_to_item(model: DailyQueueModel) -> DailyQueueItem:
    try:
        status = RequestStatus(model.status)
    except ValueError:
        logger.warning("Unknown queue status %r — defaulting to QUEUED", model.status)
        status = RequestStatus.QUEUED

    return DailyQueueItem(
        tenant_id=model.tenant_id,
        id=QueueId(str(model.id)),
        book_id=BookId(int(model.book_id)) if model.book_id is not None else None,
        source=model.source,
        status=status,
        title=model.title or "",
        author=model.author or "",
    )


class SqlalchemyDailyQueueRepo(DailyQueueRepo):
    def __init__(self, session_factory: async_sessionmaker[AsyncSession]) -> None:
        self._session_factory = session_factory

    async def enqueue(self, item: DailyQueueItem) -> Result[None, AppError]:
        tenant_id = TenantContext.get()
        qid = str(item.id)
        bid = int(item.book_id) if item.book_id is not None else None

        try:
            async with self._session_factory() as session:
                existing = await session.get(DailyQueueModel, qid)
                if existing is not None:
                    return Err(AppError.CONFLICT)

                vals = {
                    "id": qid,
                    "book_id": bid,
                    "source": item.source,
                    "status": item.status.value,
                    "title": item.title,
                    "author": item.author,
                }
                if tenant_id is not None:
                    vals["tenant_id"] = str(tenant_id)
                session.add(DailyQueueModel(**vals))
                await session.commit()

            try:
                async with self._session_factory() as session:
                    await session.execute(text(f"NOTIFY {_NOTIFY_CHANNEL}"))
                    await session.commit()
            except (SQLAlchemyError, ConnectionError, TimeoutError) as exc:
                logger.debug("[DailyQueueRepo.enqueue] NOTIFY %s failed (best-effort): %s", _NOTIFY_CHANNEL, exc)
            return Ok(None)

        except (SQLAlchemyError, ConnectionError, TimeoutError) as exc:
            logger.error("[DailyQueueRepo.enqueue] qid=%s bid=%d: %s", qid, bid, exc, exc_info=True)
            return Err(AppError.INTERNAL)

    async def mark_status(self, queue_id: QueueId, status: RequestStatus) -> Result[None, AppError]:
        tenant_id = TenantContext.get()
        qid = str(queue_id)
        status_val = status.value
        tenant_filter = "AND tenant_id = :tenant_id" if tenant_id is not None else ""

        try:
            async with self._session_factory() as session:
                params = {"qid": qid, "status": status_val}
                if tenant_id is not None:
                    params["tenant_id"] = str(tenant_id)

                result = await session.execute(
                    text(_MARK_STATUS_SQL.format(tenant_filter=tenant_filter)),
                    params,
                )
                if result.rowcount == 0:
                    row = await session.execute(
                        text(_EXISTS_SQL.format(tenant_filter=tenant_filter)),
                        {"qid": qid} if tenant_id is None else {"qid": qid, "tenant_id": str(tenant_id)},
                    )
                    existing = row.one_or_none()
                    if existing is None:
                        return Err(AppError.NOT_FOUND)
                    logger.warning(
                        "[mark_status] Attempt to transition terminal item qid=%s current_status=%s -> %s",
                        qid,
                        existing[0],
                        status_val,
                    )
                    return Err(AppError.CONFLICT)
                await session.commit()
            return Ok(None)

        except (SQLAlchemyError, ConnectionError, TimeoutError) as exc:
            logger.error("[mark_status] qid=%s -> %s: %s", qid, status_val, exc, exc_info=True)
            return Err(AppError.INTERNAL)

    async def increment_retries(self, queue_id: QueueId) -> Result[int, AppError]:
        tenant_id = TenantContext.get()
        qid = str(queue_id)
        tenant_filter = "AND tenant_id = :tenant_id" if tenant_id is not None else ""

        try:
            async with self._session_factory() as session:
                params = {"qid": qid}
                if tenant_id is not None:
                    params["tenant_id"] = str(tenant_id)

                row = await session.execute(
                    text(_INCREMENT_RETRIES_SQL.format(tenant_filter=tenant_filter)),
                    params,
                )
                result = row.one_or_none()
                if result is None:
                    return Err(AppError.NOT_FOUND)

                new_count = int(result[0])
                await session.commit()
            return Ok(new_count)

        except (SQLAlchemyError, ConnectionError, TimeoutError) as exc:
            logger.error("[increment_retries] qid=%s: %s", qid, exc, exc_info=True)
            return Err(AppError.INTERNAL)

    async def get_next_batch(self, limit: int) -> Result[list[DailyQueueItem], AppError]:
        if limit <= 0:
            return Err(AppError.INVALID_INPUT)
        if limit > _MAX_BATCH_LIMIT:
            logger.warning("[get_next_batch] limit=%d exceeds MAX=%d — rejecting.", limit, _MAX_BATCH_LIMIT)
            return Err(AppError.INVALID_INPUT)

        tenant_id = TenantContext.get()
        tenant_filter = "AND tenant_id = :tenant_id" if tenant_id is not None else ""
        try:
            async with self._session_factory() as session:
                params: dict[str, int | str] = {"limit": limit}
                if tenant_id is not None:
                    params["tenant_id"] = str(tenant_id)

                rows = await session.execute(
                    text(_CLAIM_BATCH_SQL.format(tenant_filter=tenant_filter)),
                    params,
                )
                raw_rows = rows.all()
                if raw_rows:
                    await session.commit()

            items = []
            for r in raw_rows:
                items.append(
                    DailyQueueItem(
                        tenant_id=r.tenant_id,
                        id=QueueId(str(r.id)),
                        book_id=BookId(int(r.book_id)) if r.book_id is not None else None,
                        source=r.source,
                        status=RequestStatus.PROCESSING,
                        title=r.title or "",
                        author=r.author or "",
                    )
                )
            return Ok(items)

        except (SQLAlchemyError, ConnectionError, TimeoutError) as exc:
            logger.error("[get_next_batch] %s", exc, exc_info=True)
            return Err(AppError.INTERNAL)

    async def report_queue_depth(self) -> dict[str, int]:
        """Query queue depth per status and update the Prometheus gauge.

        Returns a dict mapping status → count for logging.
        """
        depths: dict[str, int] = {}
        try:
            async with self._session_factory() as session:
                tenant_id = TenantContext.get()
                params = {"tenant_id": str(tenant_id) if tenant_id is not None else None}
                rows = await session.execute(
                    text(
                        "SELECT status, COUNT(*) AS cnt FROM daily_download_queue WHERE (:tenant_id IS NULL OR tenant_id = :tenant_id) GROUP BY status"
                    ),
                    params,
                )
                for row in rows:
                    depths[row.status] = row.cnt
                    _QUEUE_DEPTH.labels(status=row.status).set(row.cnt)
        except (SQLAlchemyError, ConnectionError, TimeoutError) as exc:
            logger.warning("[DailyQueueRepo.report_queue_depth] %s", exc, exc_info=True)
        return depths

    async def report_notification_outbox_depth(self) -> dict[str, int]:
        """Query notification_outbox depth per status and update the Prometheus gauge."""
        depths: dict[str, int] = {}
        try:
            async with self._session_factory() as session:
                tenant_id = TenantContext.get()
                params = {"tenant_id": str(tenant_id) if tenant_id is not None else None}
                rows = await session.execute(
                    text(
                        "SELECT status, COUNT(*) AS cnt FROM notification_outbox WHERE (:tenant_id IS NULL OR tenant_id = :tenant_id) GROUP BY status"
                    ),
                    params,
                )
                for row in rows:
                    depths[row.status] = row.cnt
                    _NOTIFICATION_OUTBOX_DEPTH.labels(status=row.status).set(row.cnt)
        except (SQLAlchemyError, ConnectionError, TimeoutError) as exc:
            logger.warning("[DailyQueueRepo.report_notification_outbox_depth] %s", exc, exc_info=True)
        return depths

    async def pop_next(self) -> Result[DailyQueueItem | None, AppError]:
        tenant_id = TenantContext.get()
        tenant_filter = "AND tenant_id = :tenant_id" if tenant_id is not None else ""
        try:
            async with self._session_factory() as session:
                params: dict[str, int | str] = {"limit": 1}
                if tenant_id is not None:
                    params["tenant_id"] = str(tenant_id)

                row = await session.execute(
                    text(_CLAIM_BATCH_SQL.format(tenant_filter=tenant_filter)),
                    params,
                )
                raw = row.one_or_none()
                if raw is None:
                    return Ok(None)

                item = DailyQueueItem(
                    tenant_id=raw.tenant_id,
                    id=QueueId(str(raw.id)),
                    book_id=BookId(int(raw.book_id)) if raw.book_id is not None else None,
                    source=raw.source,
                    status=RequestStatus.PROCESSING,
                    title=raw.title or "",
                    author=raw.author or "",
                )
                await session.commit()
                return Ok(item)

        except (SQLAlchemyError, ConnectionError, TimeoutError) as exc:
            logger.error("[pop_next] %s", exc, exc_info=True)
            return Err(AppError.INTERNAL)
