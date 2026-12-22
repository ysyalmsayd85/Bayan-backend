"""presentation/api/routers/admin_user_mgmt_routes.py.

Admin control room — permissions, user presence, queue status.
Extracted from admin_system_router.py (1725-line god object) in Stage 2.3.
"""

from __future__ import annotations

import json
import logging
from datetime import UTC, datetime

from fastapi import APIRouter, Depends, HTTPException, Request
from redis.exceptions import RedisError
from sqlalchemy import text
from sqlalchemy.exc import OperationalError, ProgrammingError

from application.ports.repositories.role_repo import RoleRepo
from application.use_cases.auth.assign_role_use_case import (
    AssignRoleInput,
    AssignRoleUseCase,
)
from application.use_cases.auth.revoke_role_use_case import (
    RevokeRoleInput,
    RevokeRoleUseCase,
)
from infrastructure.database.engine import get_async_session_factory
from presentation.api.auth import require_admin_permission
from presentation.api.dependencies import (
    get_assign_role_use_case,
    get_revoke_role_use_case,
    get_role_repo,
    http_error,
)
from presentation.api.schemas.admin_system import (
    AdminChangeLogOut,
    AdminPermissionItemOut,
    AdminPermissionRevokeIn,
    AdminPermissionUpdateIn,
    QueueStatusOut,
    UserPresenceOut,
    UserPresenceStatsOut,
)
from shared.errors import AppError
from shared.ids import RoleId, UserId

logger = logging.getLogger("bayan.api.admin_user_mgmt")

router = APIRouter(
    tags=["admin-system"],
)


async def _resolve_role_id(role_repo: RoleRepo, role_slug: str) -> RoleId:
    """Resolve a role slug (or numeric id) to ``RoleId``.

    The admin-room endpoints take ``role_slug`` while the assign/revoke use
    cases are keyed by numeric role id, so the slug has to be looked up first.
    """
    if role_slug.isdigit():
        return RoleId(int(role_slug))
    slug_result = await role_repo.get_by_slug(role_slug)
    if slug_result.is_err():
        raise HTTPException(
            status_code=404,
            detail={"detail": "Role or user not found.", "code": "NOT_FOUND"},
        )
    return RoleId(int(slug_result.unwrap().id))


# ── User Presence ─────────────────────────────────────────────────────────


@router.get(
    "/users/presence",
    response_model=UserPresenceStatsOut,
    dependencies=[Depends(require_admin_permission("admin.users"))],
)
async def user_presence(request: Request) -> UserPresenceStatsOut:
    """List users with online/offline status based on session data."""
    try:
        factory = get_async_session_factory()
        async with factory() as session:
            result = await session.execute(
                text(
                    "SELECT u.id AS user_id, u.display_name AS name, u.email, "
                    "s.id AS session_id, s.expires_at, s.revoked_at, "
                    "COALESCE(s.last_seen_at, s.issued_at) AS seen_at, s.ip_address "
                    "FROM user_accounts u "
                    "LEFT JOIN user_sessions s ON s.user_id = u.id "
                    "AND s.expires_at > NOW() "
                    "AND s.revoked_at IS NULL "
                    "AND COALESCE(s.last_seen_at, s.issued_at) > NOW() - INTERVAL '30 minutes' "
                    "ORDER BY u.display_name"
                ),
            )
            rows = result.all()

        user_map: dict[str, dict] = {}
        for row in rows:
            uid = str(row.user_id)
            if uid not in user_map:
                user_map[uid] = {
                    "user_id": uid,
                    "name": row.name or "",
                    "email": row.email or "",
                    "sessions": [],
                    "ip_address": None,
                    "last_seen": None,
                }
            if row.session_id is not None:
                user_map[uid]["sessions"].append(str(row.session_id))
                if row.ip_address:
                    user_map[uid]["ip_address"] = row.ip_address
                if row.seen_at is not None:
                    user_map[uid]["last_seen"] = row.seen_at

        users: list[UserPresenceOut] = []
        online_count = 0
        total_sessions = 0
        for uid, info in user_map.items():
            session_count = len(info["sessions"])
            total_sessions += session_count
            is_online = session_count > 0
            if is_online:
                online_count += 1
            users.append(
                UserPresenceOut(
                    user_id=uid,
                    name=info["name"],
                    email=info["email"],
                    is_online=is_online,
                    last_seen=(info["last_seen"].isoformat() if info["last_seen"] is not None else None),
                    session_count=session_count,
                    ip_address=info["ip_address"],
                )
            )

        total_users = len(user_map)
        return UserPresenceStatsOut(
            total_users=total_users,
            online_users=online_count,
            offline_users=total_users - online_count,
            active_sessions=total_sessions,
            users=users,
        )
    except (OperationalError, ProgrammingError) as exc:
        logger.warning("user_presence query failed (recoverable): %s", exc)
        return UserPresenceStatsOut(total_users=0, online_users=0, offline_users=0, active_sessions=0, users=[])


# ── Queue Status ──────────────────────────────────────────────────────────


@router.get(
    "/queue",
    response_model=QueueStatusOut,
    dependencies=[Depends(require_admin_permission("admin.system", "admin.monitoring"))],
)
async def queue_status() -> QueueStatusOut:
    """Detailed queue status with recent items from daily_download_queue."""
    try:
        factory = get_async_session_factory()
        async with factory() as session:
            counts_result = await session.execute(
                text("SELECT status, COUNT(*) AS cnt FROM daily_download_queue GROUP BY status"),
            )
            rows = counts_result.all()

            counts: dict[str, int] = {"queued": 0, "processing": 0, "fulfilled": 0, "failed": 0}
            total = 0
            for row in rows:
                s = row.status
                c = int(row.cnt)
                total += c
                if s in counts:
                    counts[s] = c

            recent_result = await session.execute(
                text(
                    "SELECT id, user_id, book_id, status, created_at, updated_at "
                    "FROM daily_download_queue "
                    "ORDER BY updated_at DESC LIMIT 20"
                ),
            )
            recent_items = [
                {
                    "id": str(r.id),
                    "user_id": str(r.user_id),
                    "book_id": str(r.book_id) if r.book_id else None,
                    "status": r.status,
                    "created_at": r.created_at.isoformat() if r.created_at else None,
                    "updated_at": r.updated_at.isoformat() if r.updated_at else None,
                }
                for r in recent_result.all()
            ]

        return QueueStatusOut(
            total_items=total,
            queued=counts["queued"],
            processing=counts["processing"],
            fulfilled=counts["fulfilled"],
            failed=counts["failed"],
            recent_items=recent_items,
        )
    except (OperationalError, ProgrammingError) as exc:
        logger.warning("queue_status query failed (recoverable): %s", exc)
        return QueueStatusOut(total_items=0, queued=0, processing=0, fulfilled=0, failed=0, recent_items=[])


# ── Admin Control Room ────────────────────────────────────────────────────


@router.get(
    "/admin-room/permissions",
    response_model=list[AdminPermissionItemOut],
    dependencies=[Depends(require_admin_permission("role.manage", "admin.users"))],
)
async def list_admin_permissions() -> list[AdminPermissionItemOut]:
    """List all users with their roles and permissions."""
    try:
        factory = get_async_session_factory()
        async with factory() as session:
            result = await session.execute(
                text(
                    "SELECT u.id AS user_id, u.display_name AS name, u.email, "
                    "r.id AS role_id, r.name AS role_name, r.slug AS role_slug, "
                    "p.code AS perm_slug "
                    "FROM user_accounts u "
                    "LEFT JOIN user_roles ur ON ur.user_id = u.id "
                    "LEFT JOIN roles r ON r.id = ur.role_id "
                    "LEFT JOIN role_permissions rp ON rp.role_id = r.id "
                    "LEFT JOIN permissions p ON p.id = rp.permission_id "
                    "ORDER BY u.display_name, r.slug, p.code"
                ),
            )
            rows = result.all()

        user_data: dict[str, dict] = {}
        for row in rows:
            uid = str(row.user_id)
            if uid not in user_data:
                user_data[uid] = {
                    "user_id": uid,
                    "name": row.name or "",
                    "email": row.email or "",
                    "roles_map": {},
                    "permissions": set(),
                }
            if row.role_id:
                role_key = str(row.role_id)
                if role_key not in user_data[uid]["roles_map"]:
                    user_data[uid]["roles_map"][role_key] = {
                        "id": role_key,
                        "name": row.role_name,
                        "slug": row.role_slug,
                    }
            if row.perm_slug:
                user_data[uid]["permissions"].add(row.perm_slug)

        items: list[AdminPermissionItemOut] = []
        for ud in user_data.values():
            items.append(
                AdminPermissionItemOut(
                    user_id=ud["user_id"],
                    name=ud["name"],
                    email=ud["email"],
                    roles=list(ud["roles_map"].values()),
                    permissions=sorted(ud["permissions"]),
                )
            )

        return items
    except (OperationalError, ProgrammingError) as exc:
        logger.warning("list_admin_permissions query failed (recoverable): %s", exc)
        return []


@router.post(
    "/admin-room/assign",
    dependencies=[Depends(require_admin_permission("role.manage"))],
)
async def assign_role(
    payload: AdminPermissionUpdateIn,
    request: Request,
    assign_uc: AssignRoleUseCase = Depends(get_assign_role_use_case),
    role_repo: RoleRepo = Depends(get_role_repo),
) -> dict:
    """Assign a role to a user."""
    try:
        role_id = await _resolve_role_id(role_repo, payload.role_slug)
        result = await assign_uc(
            AssignRoleInput(
                user_id=UserId(payload.user_id),
                role_id=role_id,
            )
        )
        if result.is_err():
            err = result.unwrap_err()
            if err == AppError.NOT_FOUND:
                raise HTTPException(status_code=404, detail={"detail": "Role or user not found.", "code": "NOT_FOUND"})
            if err == AppError.CONFLICT:
                return {"message": "User already has this role."}
            raise http_error(err)

        redis = getattr(request.app.state, "redis", None)
        if redis is not None:
            try:
                log_entry = json.dumps(
                    {
                        "actor": "admin",
                        "action": "role_assigned",
                        "target": f"user:{payload.user_id}",
                        "timestamp": datetime.now(UTC).isoformat(),
                        "details": {"role_slug": payload.role_slug},
                    }
                )
                await redis.lpush("bayan:admin_change_log", log_entry)
                await redis.ltrim("bayan:admin_change_log", 0, 999)
            except (RedisError, ConnectionError):
                pass

        return {"message": f"Role '{payload.role_slug}' assigned to user '{payload.user_id}'."}
    except HTTPException:
        raise
    except (OperationalError, ProgrammingError) as exc:
        logger.warning("assign_role failed (recoverable): %s", exc)
        return {"message": f"Role assignment unavailable: {exc}", "success": False}


@router.post(
    "/admin-room/revoke",
    dependencies=[Depends(require_admin_permission("role.manage"))],
)
async def revoke_role(
    payload: AdminPermissionRevokeIn,
    request: Request,
    revoke_uc: RevokeRoleUseCase = Depends(get_revoke_role_use_case),
    role_repo: RoleRepo = Depends(get_role_repo),
) -> dict:
    """Revoke a role from a user."""
    try:
        role_id = await _resolve_role_id(role_repo, payload.role_slug)
        result = await revoke_uc(
            RevokeRoleInput(
                user_id=UserId(payload.user_id),
                role_id=role_id,
            )
        )
        if result.is_err():
            err = result.unwrap_err()
            if err == AppError.NOT_FOUND:
                raise HTTPException(status_code=404, detail={"detail": "Role or user not found.", "code": "NOT_FOUND"})
            raise http_error(err)

        redis = getattr(request.app.state, "redis", None)
        if redis is not None:
            try:
                log_entry = json.dumps(
                    {
                        "actor": "admin",
                        "action": "role_revoked",
                        "target": f"user:{payload.user_id}",
                        "timestamp": datetime.now(UTC).isoformat(),
                        "details": {"role_slug": payload.role_slug},
                    }
                )
                await redis.lpush("bayan:admin_change_log", log_entry)
                await redis.ltrim("bayan:admin_change_log", 0, 999)
            except (RedisError, ConnectionError):
                pass

        return {"message": f"Role '{payload.role_slug}' revoked from user '{payload.user_id}'."}
    except HTTPException:
        raise
    except (OperationalError, ProgrammingError) as exc:
        logger.warning("revoke_role failed (recoverable): %s", exc)
        return {"message": f"Role revocation unavailable: {exc}", "success": False}


@router.get(
    "/admin-room/audit",
    response_model=AdminChangeLogOut,
    dependencies=[Depends(require_admin_permission("admin.audit"))],
)
async def admin_change_log(request: Request) -> AdminChangeLogOut:
    """Return admin change log from Redis."""
    redis = getattr(request.app.state, "redis", None)
    if redis is None:
        return AdminChangeLogOut(changes=[], total=0)

    try:
        raw_entries = await redis.lrange("bayan:admin_change_log", 0, 99)
        changes: list[dict] = []
        for entry in raw_entries:
            try:
                decoded = entry.decode() if isinstance(entry, bytes) else entry
                changes.append(json.loads(decoded))
            except (json.JSONDecodeError, TypeError):
                continue

        total_result = await redis.llen("bayan:admin_change_log")
        return AdminChangeLogOut(changes=changes, total=total_result)
    except (RedisError, ConnectionError, json.JSONDecodeError) as exc:
        logger.warning("admin_change_log failed (recoverable): %s", exc)
        return AdminChangeLogOut(changes=[], total=0)
