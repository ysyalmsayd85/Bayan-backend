"""presentation/api/routers/admin_system_ops.py.

Ingestion jobs, audit stats, maintenance, storage, services, and stats overview.
Extracted from admin_metrics_routes.py in Stage 2.3.
"""

from __future__ import annotations

import json
import logging
import os
import shutil
import time
from datetime import UTC, datetime

from fastapi import APIRouter, Depends, HTTPException, Request
from redis.exceptions import RedisError, ResponseError
from sqlalchemy import text
from sqlalchemy.exc import OperationalError, ProgrammingError

from infrastructure.database.engine import get_async_session_factory
from presentation.api.auth import require_admin_permission
from presentation.api.schemas.admin_system import (
    AuditStatsOut,
    IngestionStatsOut,
    JobStatsOut,
    MaintenanceResultOut,
    ServiceStatusListOut,
    ServiceToggleOut,
    SystemStatsOverviewOut,
)

logger = logging.getLogger("bayan.api.admin_metrics.ops")

router = APIRouter(
    tags=["admin-system"],
)

_MODULE_START_TIME: float = time.monotonic()


# ── Jobs & Audit ──────────────────────────────────────────────────────────


@router.get(
    "/jobs",
    response_model=JobStatsOut,
    dependencies=[Depends(require_admin_permission("admin.system", "admin.monitoring"))],
)
async def job_stats() -> JobStatsOut:
    """Ingestion job statistics."""
    try:
        factory = get_async_session_factory()
        async with factory() as session:
            result = await session.execute(
                text("SELECT status, COUNT(*) AS cnt FROM book_ingestion_jobs GROUP BY status"),
            )
            counts: dict[str, int] = {}
            for row in result.all():
                counts[row.status] = int(row.cnt)

            total = sum(counts.values())
            return JobStatsOut(
                total=total,
                pending=counts.get("pending", 0),
                running=counts.get("running", 0),
                completed=counts.get("completed", 0),
                failed=counts.get("failed", 0),
                by_status=counts,
            )
    except (OperationalError, ProgrammingError) as exc:
        logger.warning("job_stats query failed (recoverable): %s", exc)
        return JobStatsOut(total=0, pending=0, running=0, completed=0, failed=0, by_status={})


@router.get(
    "/audit-stats",
    response_model=AuditStatsOut,
    dependencies=[Depends(require_admin_permission("admin.audit", "admin.users"))],
)
async def audit_stats() -> AuditStatsOut:
    """Audit log statistics."""
    try:
        factory = get_async_session_factory()
        async with factory() as session:
            total = int((await session.execute(text("SELECT COUNT(*) FROM audit_log"))).scalar() or 0)
            try:
                events_today = int(
                    (
                        await session.execute(
                            text("SELECT COUNT(*) FROM audit_log WHERE DATE(timestamp) = CURRENT_DATE"),
                        )
                    ).scalar()
                    or 0
                )
            except ProgrammingError:
                events_today = 0

            try:
                result = await session.execute(
                    text("SELECT action, COUNT(*) AS cnt FROM audit_log GROUP BY action ORDER BY cnt DESC LIMIT 10"),
                )
                top_actions = [{"action": r.action, "count": int(r.cnt)} for r in result.all()]
            except ProgrammingError:
                top_actions = []

            try:
                recent_result = await session.execute(
                    text(
                        "SELECT action, actor_id::text as actor, timestamp::text as ts "
                        "FROM audit_log ORDER BY timestamp DESC LIMIT 10"
                    ),
                )
                recent_admin_actions = [
                    {"action": r.action, "actor": r.actor, "timestamp": r.ts} for r in recent_result.all()
                ]
            except ProgrammingError:
                recent_admin_actions = []

            return AuditStatsOut(
                total_events=total,
                events_today=events_today,
                top_actions=top_actions,
                recent_admin_actions=recent_admin_actions,
            )
    except (OperationalError, ProgrammingError) as exc:
        logger.warning("audit_stats query failed (recoverable): %s", exc)
        return AuditStatsOut(total_events=0, events_today=0, top_actions=[], recent_admin_actions=[])


# ── Ingestion Stats ───────────────────────────────────────────────────────


@router.get(
    "/ingestion-stats",
    response_model=IngestionStatsOut,
    dependencies=[Depends(require_admin_permission("admin.stats"))],
)
async def ingestion_stats() -> IngestionStatsOut:
    """Ingestion pipeline statistics."""
    try:
        factory = get_async_session_factory()
        async with factory() as session:
            result = await session.execute(
                text("SELECT status, COUNT(*) AS cnt FROM book_ingestion_jobs GROUP BY status"),
            )
            counts: dict[str, int] = {}
            for row in result.all():
                counts[row.status] = int(row.cnt)

            total = sum(counts.values())
            return IngestionStatsOut(
                total_jobs=total,
                pending=counts.get("pending", 0),
                processing=counts.get("processing", 0),
                completed=counts.get("completed", 0),
                failed=counts.get("failed", 0),
                needs_review=counts.get("needs_review", 0),
            )
    except (OperationalError, ProgrammingError) as exc:
        logger.warning("ingestion_stats query failed (recoverable): %s", exc)
        return IngestionStatsOut(total_jobs=0, pending=0, processing=0, completed=0, failed=0, needs_review=0)


# ── Maintenance ───────────────────────────────────────────────────────────


@router.post(
    "/maintenance/purge-failed-jobs",
    response_model=MaintenanceResultOut,
    dependencies=[Depends(require_admin_permission("admin.maintenance", "admin.system"))],
)
async def purge_failed_jobs() -> MaintenanceResultOut:
    """Purge failed ingestion jobs."""
    try:
        factory = get_async_session_factory()
        async with factory() as session:
            result = await session.execute(
                text("DELETE FROM book_ingestion_jobs WHERE status = 'failed'"),
            )
            await session.commit()
            count = result.rowcount or 0
        logger.warning("Purged %d failed jobs", count)
        return MaintenanceResultOut(success=True, message=f"Purged {count} failed jobs.", details={"count": count})
    except (OperationalError, ProgrammingError) as exc:
        logger.warning("purge_failed_jobs failed (recoverable): %s", exc)
        return MaintenanceResultOut(success=False, message=f"Purge failed: {exc}", details={})


@router.post(
    "/maintenance/cleanup-sessions",
    response_model=MaintenanceResultOut,
    dependencies=[Depends(require_admin_permission("admin.system", "admin.maintenance"))],
)
async def cleanup_sessions() -> MaintenanceResultOut:
    """Clean up expired sessions."""
    try:
        factory = get_async_session_factory()
        async with factory() as session:
            result = await session.execute(
                text("DELETE FROM user_sessions WHERE expires_at < NOW()"),
            )
            await session.commit()
            count = result.rowcount or 0
        logger.warning("Cleaned up %d expired sessions", count)
        return MaintenanceResultOut(
            success=True, message=f"Cleaned up {count} expired sessions.", details={"count": count}
        )
    except (OperationalError, ProgrammingError) as exc:
        logger.warning("cleanup_sessions failed (recoverable): %s", exc)
        return MaintenanceResultOut(success=False, message=f"Cleanup failed: {exc}", details={})


@router.post(
    "/maintenance/vacuum-db",
    response_model=MaintenanceResultOut,
    dependencies=[Depends(require_admin_permission("admin.system", "admin.maintenance"))],
)
async def vacuum_db() -> MaintenanceResultOut:
    """Run VACUUM on the database."""
    try:
        factory = get_async_session_factory()
        async with factory() as session:
            await session.execute(text("VACUUM ANALYZE"))
        logger.warning("VACUUM ANALYZE completed")
        return MaintenanceResultOut(success=True, message="VACUUM ANALYZE completed.")
    except (OperationalError, ProgrammingError) as exc:
        logger.warning("vacuum_db failed (recoverable): %s", exc)
        return MaintenanceResultOut(success=False, message=f"VACUUM failed: {exc}", details={})


@router.post(
    "/maintenance/rebuild-search-index",
    response_model=MaintenanceResultOut,
    dependencies=[Depends(require_admin_permission("admin.system", "admin.maintenance"))],
)
async def rebuild_search_index() -> MaintenanceResultOut:
    """Rebuild the search index."""
    try:
        factory = get_async_session_factory()
        async with factory() as session:
            await session.execute(text("REINDEX INDEX IF EXISTS idx_books_title_trgm"))
        logger.warning("Search index rebuilt")
        return MaintenanceResultOut(success=True, message="Search index rebuilt.")
    except (OperationalError, ProgrammingError) as exc:
        logger.warning("rebuild_search_index failed (recoverable): %s", exc)
        return MaintenanceResultOut(success=False, message=f"Rebuild failed: {exc}", details={})


# ── Storage ───────────────────────────────────────────────────────────────


@router.get("/storage", dependencies=[Depends(require_admin_permission("admin.stats"))])
async def storage_info(request: Request) -> dict[str, object]:
    """Return disk storage information."""
    try:
        usage = shutil.disk_usage(os.path.abspath(os.sep))
        return {
            "total_gb": round(usage.total / (1024**3), 2),
            "used_gb": round(usage.used / (1024**3), 2),
            "free_gb": round(usage.free / (1024**3), 2),
            "percent_used": round((usage.used / usage.total) * 100, 1),
        }
    except OSError as exc:
        logger.warning("storage_info failed (recoverable): %s", exc)
        return {"total_gb": 0, "used_gb": 0, "free_gb": 0, "percent_used": 0, "error": str(exc)}


# ── Services ──────────────────────────────────────────────────────────────


@router.get(
    "/services",
    response_model=ServiceStatusListOut,
    dependencies=[Depends(require_admin_permission("admin.system", "admin.maintenance"))],
)
async def list_service_toggles(request: Request) -> ServiceStatusListOut:
    """List service toggle states from Redis."""
    redis = getattr(request.app.state, "redis", None)
    if redis is None:
        return ServiceStatusListOut(services=[])

    try:
        services: list[ServiceToggleOut] = []
        service_names = ["scraper", "daily_discovery", "ingestion", "notifications", "chat"]
        for name in service_names:
            raw = await redis.get(f"bayan:service:{name}:enabled")
            enabled = True
            if raw:
                enabled = raw.decode() == "true" if isinstance(raw, bytes) else raw == "true"
            services.append(ServiceToggleOut(name=name, enabled=enabled))
        return ServiceStatusListOut(services=services)
    except (RedisError, ConnectionError) as exc:
        logger.warning("list_service_toggles failed (recoverable): %s", exc)
        return ServiceStatusListOut(services=[])


@router.post(
    "/services/{service_name}/toggle",
    response_model=ServiceToggleOut,
    dependencies=[Depends(require_admin_permission("admin.system", "admin.maintenance"))],
)
async def toggle_service(
    service_name: str,
    request: Request,
) -> ServiceToggleOut:
    """Toggle a service on/off."""
    redis = getattr(request.app.state, "redis", None)
    if redis is None:
        raise HTTPException(status_code=503, detail={"detail": "Redis is not available.", "code": "REDIS_UNAVAILABLE"})

    try:
        current = await redis.get(f"bayan:service:{service_name}:enabled")
        current_enabled = True
        if current:
            current_enabled = current.decode() == "true" if isinstance(current, bytes) else current == "true"

        new_state = not current_enabled
        await redis.set(f"bayan:service:{service_name}:enabled", "true" if new_state else "false")

        logger.warning("Service '%s' toggled to %s by admin", service_name, "enabled" if new_state else "disabled")

        log_entry = json.dumps(
            {
                "actor": "admin",
                "action": f"service_{'enabled' if new_state else 'disabled'}",
                "target": f"service:{service_name}",
                "timestamp": datetime.now(UTC).isoformat(),
            }
        )
        await redis.lpush("bayan:admin_change_log", log_entry)
        await redis.ltrim("bayan:admin_change_log", 0, 999)

        return ServiceToggleOut(name=service_name, enabled=new_state)
    except (RedisError, ResponseError) as exc:
        logger.warning("toggle_service failed (recoverable): %s", exc)
        raise HTTPException(
            status_code=503, detail={"detail": f"Service toggle unavailable: {exc}", "code": "SERVICE_UNAVAILABLE"}
        )


# ── Stats Overview ────────────────────────────────────────────────────────


@router.get(
    "/stats-overview",
    response_model=SystemStatsOverviewOut,
    dependencies=[Depends(require_admin_permission("admin.stats"))],
)
async def system_stats_overview() -> SystemStatsOverviewOut:
    """Comprehensive system statistics aggregated from multiple tables."""
    try:
        factory = get_async_session_factory()

        async def _safe_count(factory, query: str) -> int:
            try:
                async with factory() as session:
                    return int((await session.execute(text(query))).scalar() or 0)
            except Exception:
                return 0

        total_users = await _safe_count(factory, "SELECT COUNT(*) FROM user_accounts")
        total_books = await _safe_count(factory, "SELECT COUNT(*) FROM books")
        total_reviews = await _safe_count(factory, "SELECT COUNT(*) FROM reviews")
        total_requests = await _safe_count(factory, "SELECT COUNT(*) FROM book_requests")
        new_users_today = await _safe_count(
            factory, "SELECT COUNT(*) FROM user_accounts WHERE DATE(created_at) = CURRENT_DATE"
        )
        books_added_today = await _safe_count(
            factory, "SELECT COUNT(*) FROM books WHERE DATE(created_at) = CURRENT_DATE"
        )
        active_sessions = await _safe_count(
            factory,
            "SELECT COUNT(*) FROM user_sessions WHERE expires_at > NOW() AND (revoked IS NULL OR revoked = false)",
        )
        queue_depth = await _safe_count(
            factory, "SELECT COUNT(*) FROM daily_download_queue WHERE status IN ('queued', 'processing')"
        )

        storage_used_gb: float | None = None
        storage_free_gb: float | None = None
        try:
            usage = shutil.disk_usage(os.path.abspath(os.sep))
            storage_used_gb = round(usage.used / (1024**3), 2)
            storage_free_gb = round(usage.free / (1024**3), 2)
        except OSError:
            pass

        return SystemStatsOverviewOut(
            total_users=total_users,
            total_books=total_books,
            total_reviews=total_reviews,
            total_requests=total_requests,
            new_users_today=new_users_today,
            books_added_today=books_added_today,
            active_sessions=active_sessions,
            queue_depth=queue_depth,
            storage_used_gb=storage_used_gb,
            storage_free_gb=storage_free_gb,
        )
    except (OperationalError, ProgrammingError) as exc:
        logger.warning("system_stats_overview failed (recoverable): %s", exc)
        return SystemStatsOverviewOut(
            total_users=0,
            total_books=0,
            total_reviews=0,
            total_requests=0,
            new_users_today=0,
            books_added_today=0,
            active_sessions=0,
            queue_depth=0,
            storage_used_gb=None,
            storage_free_gb=None,
        )
