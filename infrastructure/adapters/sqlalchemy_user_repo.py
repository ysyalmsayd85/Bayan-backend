"""SQLAlchemy adapter for UserRepo port (legacy users_profiles).

SAAS TRANSFORMATION — Phase 1, S8
─────────────────────────────────
Replaces ``PostgresUserRepo``.  Operates on the legacy ``users_profiles``,
``banned_users``, and ``users_logs`` tables via SQLAlchemy ORM + text()
for complex joins.

NOTE: This adapter is a drop-in replacement for the asyncpg-based
``PostgresUserRepo`` used by admin use cases.  The auth-domain
``SqlalchemyUserAccountRepo`` (targeting ``user_accounts``) remains
the primary user store for authentication flows.
"""

from __future__ import annotations

import json
import logging
from datetime import datetime
from typing import Any

from sqlalchemy import func, select, text
from sqlalchemy.exc import SQLAlchemyError
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from application.ports.repositories.user_repo import UserRepo
from domain.entities.user import User
from domain.entities.user_profile import UserProfile
from domain.value_objects.user_status import UserStatus
from infrastructure.database.orm_models import UsersProfileModel
from shared.constants import DEFAULT_TENANT_ID
from shared.errors import AppError
from shared.ids import TenantId, UserId
from shared.result import Err, Ok, Result
from shared.tenant_context import TenantContext
from shared.time_utils import ensure_utc, utc_now

logger = logging.getLogger(__name__)


# ── Profile JSONB helpers ───────────────────────────────────────────


def _parse_jsonb(raw: str | dict[str, Any] | None) -> dict[str, Any]:
    if raw is None:
        return {}
    if isinstance(raw, dict):
        return {str(k): v for k, v in raw.items()}
    try:
        decoded = json.loads(raw)
    except (json.JSONDecodeError, TypeError):
        logger.warning("[UserRepo] Failed to parse profile_jsonb; using {}")
        return {}
    if isinstance(decoded, dict):
        return {str(k): v for k, v in decoded.items()}
    return {}


def _build_profile_jsonb(profile: UserProfile) -> str:
    return json.dumps(
        {"username": profile.username, "full_name": profile.full_name},
        ensure_ascii=False,
    )


def _ensure_utc_optional(dt: datetime | None) -> datetime | None:
    return None if dt is None else ensure_utc(dt)


# ── SQL constants ──────────────────────────────────────────────────

_SELECT_LOG_STATS_SQL = """
    SELECT
        MAX(username)                                AS username,
        MAX(full_name)                               AS full_name,
        MIN(timestamp)                               AS first_seen,
        MAX(timestamp)                               AS last_seen,
        COUNT(*)                                     AS total_actions,
        COUNT(*) FILTER (WHERE action = 'download')  AS total_downloads
    FROM users_logs
    WHERE user_id = :user_id
      {tenant_filter}
"""

_SELECT_PENDING_REQUESTS_SQL = """
    SELECT COUNT(*) AS pending_requests
    FROM book_requests
    WHERE user_id = :user_id AND status = 'pending'
      {tenant_filter}
"""

# Combined stats + pending in a single round-trip (was 2 separate queries)
_SELECT_STATS_AND_PENDING_SQL = """
    SELECT
        ls.username,
        ls.full_name,
        ls.first_seen,
        ls.last_seen,
        ls.total_actions,
        ls.total_downloads,
        COALESCE(br.pending_requests, 0) AS pending_requests
    FROM (
        SELECT
            MAX(username)                                AS username,
            MAX(full_name)                               AS full_name,
            MIN(timestamp)                               AS first_seen,
            MAX(timestamp)                               AS last_seen,
            COUNT(*)                                     AS total_actions,
            COUNT(*) FILTER (WHERE action = 'download')  AS total_downloads
        FROM users_logs
        WHERE user_id = :user_id
          {tenant_filter_log}
    ) ls
    LEFT JOIN (
        SELECT COUNT(*) AS pending_requests
        FROM book_requests
        WHERE user_id = :user_id AND status = 'pending'
          {tenant_filter_req}
    ) br ON TRUE
"""


# ═══════════════════════════════════════════════════════════════════
# Repository
# ═══════════════════════════════════════════════════════════════════


class SqlalchemyUserRepo(UserRepo):
    """SQLAlchemy implementation of ``UserRepo`` targeting legacy tables.

    Queries ``users_profiles``, ``users_logs``, ``book_requests``, and
    ``banned_users`` — matching the exact contract of ``PostgresUserRepo``.
    """

    def __init__(self, session_factory: async_sessionmaker[AsyncSession]) -> None:
        self._session_factory = session_factory

    async def get_by_id(self, user_id: UserId) -> Result[User, AppError]:
        tenant_id = TenantContext.get()
        uid = int(user_id)
        tenant_filter = "AND tenant_id = :tenant_id" if tenant_id is not None else ""
        try:
            async with self._session_factory() as session:
                stmt = select(UsersProfileModel).where(UsersProfileModel.user_id == uid)
                if tenant_id is not None:
                    stmt = stmt.where(UsersProfileModel.tenant_id == str(tenant_id))
                result = await session.execute(stmt)
                profile_model = result.scalar_one_or_none()

                if profile_model is None:
                    return Err(AppError.NOT_FOUND)

                # Single combined query for stats + pending (was 2 separate queries)
                params: dict = {"user_id": uid}
                combined_sql = _SELECT_STATS_AND_PENDING_SQL.format(
                    tenant_filter_log=tenant_filter,
                    tenant_filter_req=tenant_filter,
                )
                if tenant_id is not None:
                    params["tenant_id"] = str(tenant_id)
                combined_row = await session.execute(text(combined_sql), params)
                stats_and_pending = combined_row.one_or_none()

            profile = _row_to_profile_combined(profile_model, stats_and_pending, tenant_id)
            is_banned = bool(profile_model.is_banned) if profile_model.is_banned else False
            status = UserStatus.BANNED if is_banned else UserStatus.ACTIVE
            return Ok(
                User(
                    tenant_id=TenantId(tenant_id) if tenant_id is not None else TenantId(str(uid)),
                    id=user_id,
                    status=status,
                    profile=profile,
                )
            )

        except (SQLAlchemyError, ConnectionError, TimeoutError) as exc:
            logger.error("[UserRepo.get_by_id] uid=%d: %s", uid, exc, exc_info=True)
            return Err(AppError.INTERNAL)

    async def get_user_preferences(self, user_id: UserId) -> Result[UserProfile, AppError]:
        tenant_id = TenantContext.get()
        uid = int(user_id)
        tenant_filter = "AND tenant_id = :tenant_id" if tenant_id is not None else ""
        try:
            async with self._session_factory() as session:
                stmt = select(UsersProfileModel).where(UsersProfileModel.user_id == uid)
                if tenant_id is not None:
                    stmt = stmt.where(UsersProfileModel.tenant_id == str(tenant_id))
                result = await session.execute(stmt)
                profile_model = result.scalar_one_or_none()

                if profile_model is None:
                    tid = tenant_id or DEFAULT_TENANT_ID
                    return Ok(UserProfile(tenant_id=tid, user_id=user_id))

                # Single combined query for stats + pending (was 2 separate queries)
                params2: dict = {"user_id": uid}
                combined_sql2 = _SELECT_STATS_AND_PENDING_SQL.format(
                    tenant_filter_log=tenant_filter,
                    tenant_filter_req=tenant_filter,
                )
                if tenant_id is not None:
                    params2["tenant_id"] = str(tenant_id)
                combined_row2 = await session.execute(text(combined_sql2), params2)
                stats_and_pending2 = combined_row2.one_or_none()

            profile = _row_to_profile_combined(profile_model, stats_and_pending2, tenant_id)
            return Ok(profile)

        except (SQLAlchemyError, ConnectionError, TimeoutError) as exc:
            logger.error("[UserRepo.get_user_preferences] uid=%d: %s", uid, exc, exc_info=True)
            return Err(AppError.INTERNAL)

    async def get_count(self) -> Result[int, AppError]:
        tenant_id = TenantContext.get()
        try:
            async with self._session_factory() as session:
                stmt = select(func.count(UsersProfileModel.user_id))
                if tenant_id is not None:
                    stmt = stmt.where(UsersProfileModel.tenant_id == str(tenant_id))
                result = await session.execute(stmt)
                count = result.scalar() or 0
            return Ok(count)
        except (SQLAlchemyError, ConnectionError, TimeoutError) as exc:
            logger.error("[UserRepo.get_count] %s", exc, exc_info=True)
            return Err(AppError.UNAVAILABLE)

    async def get_count_created_since(
        self,
        since: datetime,
    ) -> Result[int, AppError]:
        tenant_id = TenantContext.get()
        try:
            async with self._session_factory() as session:
                stmt = select(func.count(UsersProfileModel.user_id)).where(
                    UsersProfileModel.joined_at >= since,
                )
                if tenant_id is not None:
                    stmt = stmt.where(UsersProfileModel.tenant_id == str(tenant_id))
                result = await session.execute(stmt)
                count = result.scalar() or 0
            return Ok(count)
        except (SQLAlchemyError, ConnectionError, TimeoutError) as exc:
            logger.error("[UserRepo.get_count_created_since] %s", exc, exc_info=True)
            return Err(AppError.UNAVAILABLE)

    async def get_banned_count(self) -> Result[int, AppError]:
        try:
            async with self._session_factory() as session:
                stmt = select(func.count()).select_from(text("banned_users"))
                tenant_id = TenantContext.get()
                if tenant_id is not None:
                    stmt = stmt.where(text("tenant_id = :tenant_id"))
                    result = await session.execute(stmt, {"tenant_id": str(tenant_id)})
                else:
                    result = await session.execute(stmt)
                count = result.scalar() or 0
            return Ok(count)
        except (SQLAlchemyError, ConnectionError, TimeoutError) as exc:
            logger.error("[UserRepo.get_banned_count] %s", exc, exc_info=True)
            return Err(AppError.UNAVAILABLE)

    async def save(self, user: User) -> Result[None, AppError]:
        tenant_id = TenantContext.get()
        uid = int(user.id)
        p = user.profile
        try:
            async with self._session_factory() as session:
                if p is not None:
                    created_at = ensure_utc(p.created_at) if isinstance(p.created_at, datetime) else utc_now()
                    jsonb_str = _build_profile_jsonb(p)

                    stmt = select(UsersProfileModel).where(UsersProfileModel.user_id == uid)
                    if tenant_id is not None:
                        stmt = stmt.where(UsersProfileModel.tenant_id == str(tenant_id))
                    result = await session.execute(stmt)
                    existing = result.scalar_one_or_none()

                    if existing:
                        existing.preferred_style = p.preferred_style
                        existing.favorite_genre = p.favorite_genre
                        existing.profile_jsonb = jsonb_str
                    else:
                        vals = {
                            "user_id": uid,
                            "first_name": p.full_name or "",
                            "preferred_style": p.preferred_style,
                            "favorite_genre": p.favorite_genre,
                            "profile_jsonb": jsonb_str,
                            "joined_at": created_at,
                        }
                        if p.username:
                            vals["username"] = p.username
                        if tenant_id is not None:
                            vals["tenant_id"] = str(tenant_id)
                        session.add(UsersProfileModel(**vals))

                if user.is_banned:
                    await session.execute(
                        text("INSERT INTO banned_users (user_id) VALUES (:uid) ON CONFLICT DO NOTHING"),
                        {"uid": uid},
                    )
                else:
                    await session.execute(
                        text("DELETE FROM banned_users WHERE user_id = :uid"),
                        {"uid": uid},
                    )
                await session.commit()
            return Ok(None)
        except (SQLAlchemyError, ConnectionError, TimeoutError) as exc:
            logger.error("[UserRepo.save] uid=%d: %s", uid, exc, exc_info=True)
            return Err(AppError.INTERNAL)

    async def list_users(
        self,
        *,
        page: int = 1,
        page_size: int = 20,
    ) -> Result[tuple[list[User], int], AppError]:
        tenant_id = TenantContext.get()
        if page < 1 or page_size < 1:
            return Err(AppError.INVALID_INPUT)
        effective_size = min(page_size, 100)
        offset = (page - 1) * effective_size
        try:
            async with self._session_factory() as session:
                count_stmt = select(func.count(UsersProfileModel.user_id))
                if tenant_id is not None:
                    count_stmt = count_stmt.where(UsersProfileModel.tenant_id == str(tenant_id))
                count_result = await session.execute(count_stmt)
                total = count_result.scalar() or 0

                stmt = select(UsersProfileModel).order_by(UsersProfileModel.joined_at.desc())
                if tenant_id is not None:
                    stmt = stmt.where(UsersProfileModel.tenant_id == str(tenant_id))
                stmt = stmt.offset(offset).limit(effective_size)
                result = await session.execute(stmt)
                models = result.scalars().all()
            users = []
            for m in models:
                is_banned = bool(m.is_banned) if m.is_banned else False
                status = UserStatus.BANNED if is_banned else UserStatus.ACTIVE
                users.append(
                    User(
                        tenant_id=TenantId(m.tenant_id or str(tenant_id)),
                        id=UserId(str(m.user_id)),
                        status=status,
                    )
                )
            return Ok((users, total))
        except (SQLAlchemyError, ConnectionError, TimeoutError) as exc:
            logger.error("[UserRepo.list_users] %s", exc, exc_info=True)
            return Err(AppError.UNAVAILABLE)

    async def get_by_email(self, email: str) -> Result[User, AppError]:
        return Err(AppError.NOT_FOUND)

    async def get_by_identity(self, provider: str, provider_identity: str) -> Result[UserId, AppError]:
        return Err(AppError.NOT_FOUND)

    async def get_pending_deletion_users(self, older_than_days: int = 30) -> Result[list[User], AppError]:
        return Ok([])

    async def delete(self, user_id: UserId) -> Result[None, AppError]:
        uid = int(user_id)
        try:
            tenant_id = TenantContext.get()
            async with self._session_factory() as session:
                params: dict[str, object] = {"uid": uid, "tenant_id": str(tenant_id) if tenant_id is not None else None}
                await session.execute(
                    text(
                        "DELETE FROM users_profiles WHERE user_id = :uid AND (:tenant_id IS NULL OR tenant_id = :tenant_id)"
                    ),
                    params,
                )
                await session.execute(
                    text(
                        "DELETE FROM banned_users WHERE user_id = :uid AND (:tenant_id IS NULL OR tenant_id = :tenant_id)"
                    ),
                    params,
                )
                await session.commit()
            return Ok(None)
        except (SQLAlchemyError, ConnectionError, TimeoutError) as exc:
            logger.error("[UserRepo.delete] uid=%d: %s", uid, exc, exc_info=True)
            return Err(AppError.UNAVAILABLE)


# ── Profile mapper ──────────────────────────────────────────────────


def _row_to_profile(
    profile_model: UsersProfileModel,
    stats_row: Any,
    pending_row: Any,
    tenant_id: str | None,
) -> UserProfile:
    extra = _parse_jsonb(profile_model.profile_jsonb)
    joined_raw = profile_model.joined_at
    joined_at = ensure_utc(joined_raw) if joined_raw is not None else utc_now()

    stats = stats_row
    pending = pending_row

    return UserProfile(
        tenant_id=TenantId(profile_model.tenant_id or str(tenant_id)),
        user_id=UserId(str(profile_model.user_id)),
        preferred_style=profile_model.preferred_style or "عادي",
        favorite_genre=profile_model.favorite_genre,
        created_at=joined_at,
        username=stats.username if stats and stats.username else extra.get("username"),
        full_name=stats.full_name if stats and stats.full_name else extra.get("full_name"),
        first_seen=_ensure_utc_optional(stats.first_seen) if stats else None,
        last_seen=_ensure_utc_optional(stats.last_seen) if stats else None,
        total_actions=int(stats.total_actions or 0) if stats else 0,
        total_downloads=int(stats.total_downloads or 0) if stats else 0,
        pending_requests=int(pending.pending_requests or 0) if pending else 0,
    )


def _row_to_profile_combined(
    profile_model: UsersProfileModel,
    combined_row: Any,
    tenant_id: str | None,
) -> UserProfile:
    """Build UserProfile from a single combined stats+pending row."""
    extra = _parse_jsonb(profile_model.profile_jsonb)
    joined_raw = profile_model.joined_at
    joined_at = ensure_utc(joined_raw) if joined_raw is not None else utc_now()

    row = combined_row

    return UserProfile(
        tenant_id=TenantId(profile_model.tenant_id or str(tenant_id)),
        user_id=UserId(str(profile_model.user_id)),
        preferred_style=profile_model.preferred_style or "عادي",
        favorite_genre=profile_model.favorite_genre,
        created_at=joined_at,
        username=row.username if row and row.username else extra.get("username"),
        full_name=row.full_name if row and row.full_name else extra.get("full_name"),
        first_seen=_ensure_utc_optional(row.first_seen) if row else None,
        last_seen=_ensure_utc_optional(row.last_seen) if row else None,
        total_actions=int(row.total_actions or 0) if row else 0,
        total_downloads=int(row.total_downloads or 0) if row else 0,
        pending_requests=int(row.pending_requests or 0) if row else 0,
    )
