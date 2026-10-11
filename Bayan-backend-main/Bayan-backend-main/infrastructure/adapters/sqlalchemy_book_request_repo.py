"""SQLAlchemy adapter for the BookRequestRepo application port.

Uses the correct ORM ``BookRequestModel`` from ``book_models.py`` for read
queries; keeps ``text()`` for FOR UPDATE SKIP LOCKED and batch operations.
"""

from __future__ import annotations

import logging
from datetime import UTC, datetime
from typing import Any

from sqlalchemy import select, text
from sqlalchemy.exc import SQLAlchemyError
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from application.ports.repositories.book_request_repo import BookRequestRepo
from domain.entities.book_request import BookRequest, RequestStatus
from infrastructure.database.book_models import BookRequestModel as BRModel
from shared.errors import AppError
from shared.ids import BookId, RequestId, UserId
from shared.result import Err as ErrResult
from shared.result import Ok as OkResult
from shared.result import Result
from shared.tenant_context import TenantContext
from shared.time_utils import ensure_utc, utc_now

__all__ = ["SqlalchemyBookRequestRepo"]

logger = logging.getLogger(__name__)

_MAX_PENDING_LIMIT: int = 500
_MAX_USER_REQUESTS_LIMIT: int = 200

_SELECT_COLS = "id, user_id, book_id, status, requested_at, tenant_id, title, author, notes"

_SELECT_BY_ID_SQL = """
    SELECT {cols}
    FROM book_requests
    WHERE id = :rid
      {tenant_filter}
"""

_SELECT_BY_USER_AND_BOOK_SQL = """
    SELECT id, user_id, book_id, status, requested_at, tenant_id, title, author, notes
    FROM book_requests
    WHERE user_id = :uid
      AND (:bid IS NULL AND book_id IS NULL OR :bid IS NOT NULL AND book_id = :bid)
      {tenant_filter}
"""

_SELECT_BY_USER_SQL = """
    SELECT id, user_id, book_id, status, requested_at, tenant_id, title, author, notes
    FROM book_requests
    WHERE user_id = :uid
      {tenant_filter}
    ORDER BY requested_at DESC
    LIMIT :limit_val
"""

_SELECT_BY_USER_FILTERED_SQL = """
    SELECT id, user_id, book_id, status, requested_at, tenant_id, title, author, notes
    FROM book_requests
    WHERE user_id = :uid
      AND status = :status_val
      {tenant_filter}
    ORDER BY requested_at DESC
    LIMIT :limit_val
"""

_COUNT_BY_STATUS_SQL = """
    SELECT COUNT(*) AS n
    FROM book_requests
    WHERE status = :status_val
      {tenant_filter}
"""

_COUNT_BY_USER_SQL = """
    SELECT COUNT(*) AS n
    FROM book_requests
    WHERE user_id = :uid
      {tenant_filter}
"""

_COUNT_BY_USER_FILTERED_SQL = """
    SELECT COUNT(*) AS n
    FROM book_requests
    WHERE user_id = :uid
      AND status = :status_val
      {tenant_filter}
"""

_SELECT_PENDING_SQL = """
    SELECT id, user_id, book_id, status, requested_at, tenant_id, title, author, notes
    FROM book_requests
    WHERE status = 'pending'
      {tenant_filter}
    ORDER BY requested_at ASC, id ASC
    LIMIT :limit_val
    FOR UPDATE SKIP LOCKED
"""

_SELECT_PENDING_FOR_BOOK_SQL = """
    SELECT id, user_id, book_id, status, requested_at, tenant_id, title, author, notes
    FROM book_requests
    WHERE status = 'pending' AND book_id = :bid
      {tenant_filter}
    ORDER BY requested_at ASC, id ASC
    LIMIT :limit_val
"""

_UPSERT_SQL = """
    INSERT INTO book_requests (id, user_id, book_id, status, requested_at,
        title, author, notes {tenant_column})
    VALUES (:rid, :uid, :bid, :status_val, :requested_at,
        :title, :author, :notes {tenant_value})
    ON CONFLICT (id) DO UPDATE SET
        status = EXCLUDED.status,
        title = EXCLUDED.title,
        author = EXCLUDED.author,
        notes = EXCLUDED.notes
"""

_SELECT_ALL_SQL = """
    SELECT id, user_id, book_id, status, requested_at, tenant_id, title, author, notes
    FROM book_requests
    {status_filter}
    {tenant_filter}
    ORDER BY requested_at DESC, id DESC
    LIMIT :limit_val OFFSET :offset_val
"""

_COUNT_ALL_SQL = """
    SELECT COUNT(*) AS n
    FROM book_requests
    {status_filter}
    {tenant_filter}
"""

_DELETE_SQL = """
    DELETE FROM book_requests
    WHERE id = :rid
      {tenant_filter}
"""


def _model_to_book_request(model: BRModel) -> BookRequest:
    try:
        status = RequestStatus(model.status)
    except ValueError:
        logger.warning(
            "[sqlalchemy_book_request_repo] Unknown status %r — defaulting to PENDING.",
            model.status,
        )
        status = RequestStatus.PENDING

    requested_at = ensure_utc(model.requested_at) if model.requested_at is not None else utc_now()

    return BookRequest(
        tenant_id=model.tenant_id,
        id=RequestId(str(model.id)),
        user_id=UserId(str(model.user_id)),
        book_id=BookId(int(model.book_id)) if model.book_id is not None else None,
        status=status,
        requested_at=requested_at,
        title=model.title or "",
        author=model.author or "",
        notes=model.notes or "",
    )


def _row_to_book_request(row: tuple | Any) -> BookRequest:
    try:
        status = RequestStatus(row[3])
    except ValueError:
        logger.warning(
            "[sqlalchemy_book_request_repo] Unknown status %r — defaulting to PENDING.",
            row[3],
        )
        status = RequestStatus.PENDING

    raw_dt = row[4]
    requested_at = ensure_utc(raw_dt) if raw_dt is not None else utc_now()

    return BookRequest(
        tenant_id=row[5],
        id=RequestId(str(row[0])),
        user_id=UserId(str(row[1])),
        book_id=BookId(int(row[2])) if row[2] is not None else None,
        status=status,
        requested_at=requested_at,
        title=row[6] if len(row) > 6 and row[6] is not None else "",
        author=row[7] if len(row) > 7 and row[7] is not None else "",
        notes=row[8] if len(row) > 8 and row[8] is not None else "",
    )


class SqlalchemyBookRequestRepo(BookRequestRepo):
    """SQLAlchemy implementation of the ``BookRequestRepo`` application port.

    Uses ``BookRequestModel`` from ``book_models.py`` for simple CRUD queries;
    falls back to ``text()`` for FOR UPDATE SKIP LOCKED and batch operations.
    """

    def __init__(self, session_factory: async_sessionmaker[AsyncSession]) -> None:
        self._session_factory = session_factory

    async def get_by_id(self, request_id: RequestId) -> Result[BookRequest, AppError]:
        rid = str(request_id)
        try:
            async with self._session_factory() as session:
                stmt = select(BRModel).where(BRModel.id == rid)
                tenant_id = TenantContext.get()
                if tenant_id is not None:
                    stmt = stmt.where(BRModel.tenant_id == str(tenant_id))
                result = await session.execute(stmt)
                model = result.scalar_one_or_none()
            if model is None:
                return ErrResult(AppError.NOT_FOUND)
            return OkResult(_model_to_book_request(model))
        except (SQLAlchemyError, ConnectionError, TimeoutError) as exc:
            logger.error("[SqlalchemyBookRequestRepo.get_by_id] rid=%s: %s", rid, exc, exc_info=True)
            return ErrResult(AppError.UNAVAILABLE)

    async def find_by_user_and_book(
        self,
        user_id: UserId,
        book_id: BookId | None,
    ) -> Result[BookRequest | None, AppError]:
        tenant_id = TenantContext.get()
        uid = user_id
        try:
            async with self._session_factory() as session:
                params: dict[str, Any] = {"uid": uid, "tenant_id": str(tenant_id) if tenant_id is not None else None}
                if book_id is not None:
                    params["bid"] = int(book_id)
                    sql = text("""
                        SELECT id, user_id, book_id, status, requested_at, tenant_id, title, author, notes
                        FROM book_requests
                        WHERE user_id = :uid AND book_id = :bid
                          AND (:tenant_id IS NULL OR tenant_id = :tenant_id)
                    """)
                else:
                    sql = text("""
                        SELECT id, user_id, book_id, status, requested_at, tenant_id, title, author, notes
                        FROM book_requests
                        WHERE user_id = :uid AND book_id IS NULL
                          AND (:tenant_id IS NULL OR tenant_id = :tenant_id)
                    """)
                result = await session.execute(sql, params)
                row = result.one_or_none()
            if row is None:
                return OkResult(None)
            return OkResult(_row_to_book_request(row))
        except (SQLAlchemyError, ConnectionError, TimeoutError) as exc:
            logger.error(
                "[SqlalchemyBookRequestRepo.find_by_user_and_book] uid=%s bid=%s: %s",
                uid,
                book_id,
                exc,
                exc_info=True,
            )
            return ErrResult(AppError.UNAVAILABLE)

    async def get_by_user(
        self,
        user_id: UserId,
        *,
        status: RequestStatus | None = None,
        limit: int = _MAX_USER_REQUESTS_LIMIT,
    ) -> Result[list[BookRequest], AppError]:
        tenant_id = TenantContext.get()
        uid = user_id
        effective_limit = min(max(1, limit), _MAX_USER_REQUESTS_LIMIT)
        tenant_fragment = "AND tenant_id = :tenant_id" if tenant_id is not None else ""
        try:
            async with self._session_factory() as session:
                if status is not None:
                    params: dict[str, Any] = {
                        "uid": uid,
                        "status_val": status.value,
                        "limit_val": effective_limit,
                    }
                    if tenant_id is not None:
                        params["tenant_id"] = str(tenant_id)
                    result = await session.execute(
                        text(_SELECT_BY_USER_FILTERED_SQL.format(tenant_filter=tenant_fragment)),
                        params,
                    )
                else:
                    params = {"uid": uid, "limit_val": effective_limit}
                    if tenant_id is not None:
                        params["tenant_id"] = str(tenant_id)
                    result = await session.execute(
                        text(_SELECT_BY_USER_SQL.format(tenant_filter=tenant_fragment)),
                        params,
                    )
                rows = result.all()
            return OkResult([_row_to_book_request(r) for r in rows])
        except (SQLAlchemyError, ConnectionError, TimeoutError) as exc:
            logger.error("[SqlalchemyBookRequestRepo.get_by_user] uid=%s: %s", uid, exc, exc_info=True)
            return ErrResult(AppError.UNAVAILABLE)

    async def list_all(
        self,
        *,
        page: int = 1,
        page_size: int = 20,
        status: RequestStatus | None = None,
    ) -> Result[tuple[list[BookRequest], int], AppError]:
        if page < 1 or page_size < 1:
            return ErrResult(AppError.INVALID_INPUT)
        effective_size = min(page_size, 100)
        offset = (page - 1) * effective_size
        tenant_id = TenantContext.get()
        has_status = status is not None
        has_tenant = tenant_id is not None
        status_filter = "WHERE status = :status_val" if has_status else ""
        if has_tenant:
            tenant_fragment = "AND tenant_id = :tenant_id" if has_status else "WHERE tenant_id = :tenant_id"
        else:
            tenant_fragment = ""
        try:
            async with self._session_factory() as session:
                params_count: dict[str, Any] = {}
                if tenant_id is not None:
                    params_count["tenant_id"] = str(tenant_id)
                if has_status:
                    params_count["status_val"] = status.value  # type: ignore[union-attr]
                count_result = await session.execute(
                    text(_COUNT_ALL_SQL.format(status_filter=status_filter, tenant_filter=tenant_fragment)),
                    params_count,
                )
                count_row = count_result.one_or_none()
                total = int(count_row[0]) if count_row is not None else 0

                params: dict[str, Any] = {"limit_val": effective_size, "offset_val": offset}
                if tenant_id is not None:
                    params["tenant_id"] = str(tenant_id)
                if has_status:
                    params["status_val"] = status.value  # type: ignore[union-attr]
                result = await session.execute(
                    text(_SELECT_ALL_SQL.format(status_filter=status_filter, tenant_filter=tenant_fragment)),
                    params,
                )
                rows = result.all()
            return OkResult(([_row_to_book_request(r) for r in rows], total))
        except (SQLAlchemyError, ConnectionError, TimeoutError) as exc:
            logger.error("[SqlalchemyBookRequestRepo.list_all] %s", exc, exc_info=True)
            return ErrResult(AppError.UNAVAILABLE)

    async def count_by_status(
        self,
        status: RequestStatus,
    ) -> Result[int, AppError]:
        tenant_id = TenantContext.get()
        status_val = status.value
        tenant_fragment = "AND tenant_id = :tenant_id" if tenant_id is not None else ""
        try:
            async with self._session_factory() as session:
                params: dict[str, Any] = {"status_val": status_val}
                if tenant_id is not None:
                    params["tenant_id"] = str(tenant_id)
                result = await session.execute(
                    text(_COUNT_BY_STATUS_SQL.format(tenant_filter=tenant_fragment)),
                    params,
                )
                row = result.one_or_none()
            count = int(row[0]) if row is not None else 0
            return OkResult(count)
        except (SQLAlchemyError, ConnectionError, TimeoutError) as exc:
            logger.error("[SqlalchemyBookRequestRepo.count_by_status] status=%s: %s", status_val, exc, exc_info=True)
            return ErrResult(AppError.UNAVAILABLE)

    async def count_by_user(
        self,
        user_id: UserId,
        *,
        status: RequestStatus | None = None,
    ) -> Result[int, AppError]:
        tenant_id = TenantContext.get()
        uid = user_id
        tenant_fragment = "AND tenant_id = :tenant_id" if tenant_id is not None else ""
        try:
            async with self._session_factory() as session:
                if status is not None:
                    params: dict[str, Any] = {"uid": uid, "status_val": status.value}
                    if tenant_id is not None:
                        params["tenant_id"] = str(tenant_id)
                    result = await session.execute(
                        text(_COUNT_BY_USER_FILTERED_SQL.format(tenant_filter=tenant_fragment)),
                        params,
                    )
                else:
                    params = {"uid": uid}
                    if tenant_id is not None:
                        params["tenant_id"] = str(tenant_id)
                    result = await session.execute(
                        text(_COUNT_BY_USER_SQL.format(tenant_filter=tenant_fragment)),
                        params,
                    )
                row = result.one_or_none()
            count = int(row[0]) if row is not None else 0
            return OkResult(count)
        except (SQLAlchemyError, ConnectionError, TimeoutError) as exc:
            logger.error("[SqlalchemyBookRequestRepo.count_by_user] uid=%s: %s", uid, exc, exc_info=True)
            return ErrResult(AppError.UNAVAILABLE)

    async def delete(
        self,
        request_id: RequestId,
    ) -> Result[None, AppError]:
        rid = str(request_id)
        tenant_id = TenantContext.get()
        tenant_fragment = "AND tenant_id = :tenant_id" if tenant_id is not None else ""
        try:
            async with self._session_factory() as session:
                params: dict[str, Any] = {"rid": rid}
                if tenant_id is not None:
                    params["tenant_id"] = str(tenant_id)
                result = await session.execute(
                    text(_DELETE_SQL.format(tenant_filter=tenant_fragment)),
                    params,
                )
                await session.commit()
                if result.rowcount == 0:
                    return ErrResult(AppError.NOT_FOUND)
            return OkResult(None)
        except (SQLAlchemyError, ConnectionError, TimeoutError) as exc:
            logger.error("[SqlalchemyBookRequestRepo.delete] rid=%s: %s", rid, exc, exc_info=True)
            return ErrResult(AppError.UNAVAILABLE)

    async def get_pending_requests(
        self,
        limit: int,
    ) -> Result[list[BookRequest], AppError]:
        if limit <= 0:
            return ErrResult(AppError.INVALID_INPUT)
        effective_limit = min(limit, _MAX_PENDING_LIMIT)
        tenant_id = TenantContext.get()
        tenant_fragment = "AND tenant_id = :tenant_id" if tenant_id is not None else ""
        try:
            async with self._session_factory() as session:
                params: dict[str, Any] = {"limit_val": effective_limit}
                if tenant_id is not None:
                    params["tenant_id"] = str(tenant_id)
                result = await session.execute(
                    text(_SELECT_PENDING_SQL.format(tenant_filter=tenant_fragment)),
                    params,
                )
                rows = result.all()
            return OkResult([_row_to_book_request(r) for r in rows])
        except (SQLAlchemyError, ConnectionError, TimeoutError) as exc:
            logger.error("[SqlalchemyBookRequestRepo.get_pending_requests] %s", exc, exc_info=True)
            return ErrResult(AppError.UNAVAILABLE)

    async def get_pending_requests_for_book(
        self,
        book_id: BookId,
        limit: int = _MAX_PENDING_LIMIT,
    ) -> Result[list[BookRequest], AppError]:
        if limit <= 0:
            return ErrResult(AppError.INVALID_INPUT)
        tenant_id = TenantContext.get()
        effective_limit = min(limit, _MAX_PENDING_LIMIT)
        bid = int(book_id)
        tenant_fragment = "AND tenant_id = :tenant_id" if tenant_id is not None else ""
        try:
            async with self._session_factory() as session:
                params: dict[str, Any] = {"bid": bid, "limit_val": effective_limit}
                if tenant_id is not None:
                    params["tenant_id"] = str(tenant_id)
                result = await session.execute(
                    text(_SELECT_PENDING_FOR_BOOK_SQL.format(tenant_filter=tenant_fragment)),
                    params,
                )
                rows = result.all()
            return OkResult([_row_to_book_request(r) for r in rows])
        except (SQLAlchemyError, ConnectionError, TimeoutError) as exc:
            logger.error(
                "[SqlalchemyBookRequestRepo.get_pending_requests_for_book] bid=%d: %s",
                bid,
                exc,
                exc_info=True,
            )
            return ErrResult(AppError.UNAVAILABLE)

    async def save(self, request: BookRequest) -> Result[None, AppError]:
        tenant_id = TenantContext.get()
        rid = str(request.id)
        uid = request.user_id
        bid = int(request.book_id) if request.book_id is not None else None
        status_val = request.status.value
        raw_dt = request.requested_at
        # requested_at maps to a TIMESTAMPTZ column — always store an aware
        # UTC value, consistent with save_batch() below (LB4/RD1).
        requested_at = ensure_utc(raw_dt) if isinstance(raw_dt, datetime) else datetime.now(UTC)
        try:
            async with self._session_factory() as session:
                if tenant_id is not None:
                    sql = _UPSERT_SQL.format(tenant_column=", tenant_id", tenant_value=", :sa_tenant")
                    await session.execute(
                        text(sql),
                        {
                            "rid": rid,
                            "uid": uid,
                            "bid": bid,
                            "status_val": status_val,
                            "requested_at": requested_at,
                            "title": request.title,
                            "author": request.author,
                            "notes": request.notes,
                            "sa_tenant": str(tenant_id),
                        },
                    )
                else:
                    sql = _UPSERT_SQL.format(tenant_column="", tenant_value="")
                    await session.execute(
                        text(sql),
                        {
                            "rid": rid,
                            "uid": uid,
                            "bid": bid,
                            "status_val": status_val,
                            "requested_at": requested_at,
                            "title": request.title,
                            "author": request.author,
                            "notes": request.notes,
                        },
                    )
                await session.commit()
            return OkResult(None)
        except (SQLAlchemyError, ConnectionError, TimeoutError) as exc:
            logger.error("[SqlalchemyBookRequestRepo.save] rid=%s: %s", rid, exc, exc_info=True)
            return ErrResult(AppError.INTERNAL)

    async def save_batch(
        self,
        requests: list[BookRequest],
    ) -> Result[None, AppError]:
        if not requests:
            return OkResult(None)

        tenant_id = TenantContext.get()
        try:
            async with self._session_factory() as session:
                if tenant_id is not None:
                    sql = _UPSERT_SQL.format(tenant_column=", tenant_id", tenant_value=", :sa_tenant")
                else:
                    sql = _UPSERT_SQL.format(tenant_column="", tenant_value="")

                for r in requests:
                    raw_dt = r.requested_at
                    requested_at = ensure_utc(raw_dt) if isinstance(raw_dt, datetime) else datetime.now(UTC)
                    params: dict[str, Any] = {
                        "rid": str(r.id),
                        "uid": r.user_id,
                        "bid": int(r.book_id) if r.book_id is not None else None,
                        "status_val": r.status.value,
                        "requested_at": requested_at,
                        "title": r.title,
                        "author": r.author,
                        "notes": r.notes,
                    }
                    if tenant_id is not None:
                        params["sa_tenant"] = str(tenant_id)
                    await session.execute(text(sql), params)

                await session.commit()
            return OkResult(None)
        except (SQLAlchemyError, ConnectionError, TimeoutError) as exc:
            logger.error("[SqlalchemyBookRequestRepo.save_batch] %s", exc, exc_info=True)
            return ErrResult(AppError.INTERNAL)
