"""presentation/api/routers/admin_monitoring_reports.py.

Monitoring rules/alerts and report generation.
Extracted from admin_metrics_routes.py in Stage 2.3.
"""

from __future__ import annotations

import json
import logging
import time
import uuid
from datetime import UTC, datetime

from fastapi import APIRouter, Depends, HTTPException, Request
from redis.exceptions import RedisError
from sqlalchemy import text
from sqlalchemy.exc import OperationalError, ProgrammingError

from infrastructure.database.engine import get_async_session_factory
from presentation.api.auth import require_admin_permission
from presentation.api.schemas.admin_system import (
    MonitoringRuleIn,
    MonitoringRuleOut,
    ReportConfigOut,
)

logger = logging.getLogger("bayan.api.admin_metrics.monitoring")

router = APIRouter(
    tags=["admin-system"],
)

_MODULE_START_TIME: float = time.monotonic()

_MONITORING_METRICS = [
    "error_rate",
    "queue_depth",
    "response_time",
    "disk_usage",
    "memory_usage",
    "failed_jobs",
]

_REPORT_TYPES = [
    {"type": "user_activity", "description": "User registration and activity trends"},
    {"type": "book_catalog", "description": "Book collection statistics by category/status"},
    {"type": "ingestion_performance", "description": "Ingestion pipeline performance metrics"},
    {"type": "content_moderation", "description": "Content reports and resolution stats"},
    {"type": "system_health_history", "description": "Health check history"},
]


# ── Monitoring Rules ──────────────────────────────────────────────────────


@router.get(
    "/monitoring/rules",
    response_model=list[MonitoringRuleOut],
    dependencies=[Depends(require_admin_permission("admin.monitoring"))],
)
async def list_monitoring_rules(request: Request) -> list[MonitoringRuleOut]:
    """List all monitoring rules from Redis."""
    redis = getattr(request.app.state, "redis", None)
    if redis is None:
        return []

    try:
        rules: list[MonitoringRuleOut] = []
        cursor = 0
        while True:
            cursor, keys = await redis.scan(cursor=cursor, match="bayan:monitoring:rules:*", count=100)
            for key in keys:
                key_str = key.decode() if isinstance(key, bytes) else str(key)
                raw = await redis.get(key_str)
                if raw:
                    decoded = raw.decode() if isinstance(raw, bytes) else raw
                    data = json.loads(decoded)
                    rules.append(MonitoringRuleOut(**data))
            if cursor == 0:
                break

        rules.sort(key=lambda r: r.name)
        return rules
    except (RedisError, ConnectionError, json.JSONDecodeError) as exc:
        logger.warning("list_monitoring_rules failed (recoverable): %s", exc)
        return []


@router.post(
    "/monitoring/rules",
    response_model=MonitoringRuleOut,
    dependencies=[Depends(require_admin_permission("admin.monitoring"))],
)
async def create_or_update_monitoring_rule(
    payload: MonitoringRuleIn,
    request: Request,
) -> MonitoringRuleOut:
    """Create or update a monitoring rule in Redis."""
    if payload.metric not in _MONITORING_METRICS:
        raise HTTPException(
            status_code=400,
            detail={
                "detail": f"Unknown metric '{payload.metric}'. Valid: {_MONITORING_METRICS}",
                "code": "BAD_REQUEST",
            },
        )

    redis = getattr(request.app.state, "redis", None)
    if redis is None:
        raise HTTPException(status_code=503, detail={"detail": "Redis is not available.", "code": "REDIS_UNAVAILABLE"})

    try:
        rule_id: str | None = None
        cursor = 0
        while True:
            cursor, keys = await redis.scan(cursor=cursor, match="bayan:monitoring:rules:*", count=100)
            for key in keys:
                key_str = key.decode() if isinstance(key, bytes) else str(key)
                raw = await redis.get(key_str)
                if raw:
                    decoded = raw.decode() if isinstance(raw, bytes) else raw
                    data = json.loads(decoded)
                    if data.get("name") == payload.name:
                        rule_id = data["id"]
                        break
            if cursor == 0 or rule_id:
                break

        if rule_id is None:
            rule_id = uuid.uuid4().hex[:12]

        last_triggered: str | None = None
        if rule_id:
            existing_raw = await redis.get(f"bayan:monitoring:rules:{rule_id}")
            if existing_raw:
                existing_decoded = existing_raw.decode() if isinstance(existing_raw, bytes) else existing_raw
                existing_data = json.loads(existing_decoded)
                last_triggered = existing_data.get("last_triggered")

        rule_data = {
            "id": rule_id,
            "name": payload.name,
            "metric": payload.metric,
            "threshold": payload.threshold,
            "enabled": payload.enabled,
            "last_triggered": last_triggered,
        }
        await redis.set(f"bayan:monitoring:rules:{rule_id}", json.dumps(rule_data))

        return MonitoringRuleOut(**rule_data)
    except HTTPException:
        raise
    except (RedisError, ConnectionError, json.JSONDecodeError) as exc:
        logger.warning("create_or_update_monitoring_rule failed (recoverable): %s", exc)
        raise HTTPException(
            status_code=503,
            detail={"detail": f"Monitoring rule save unavailable: {exc}", "code": "SERVICE_UNAVAILABLE"},
        )


@router.delete(
    "/monitoring/rules/{rule_id}",
    dependencies=[Depends(require_admin_permission("admin.monitoring"))],
)
async def delete_monitoring_rule(
    rule_id: str,
    request: Request,
) -> dict:
    """Delete a monitoring rule from Redis."""
    redis = getattr(request.app.state, "redis", None)
    if redis is None:
        raise HTTPException(status_code=503, detail={"detail": "Redis is not available.", "code": "REDIS_UNAVAILABLE"})

    try:
        key = f"bayan:monitoring:rules:{rule_id}"
        exists = await redis.exists(key)
        if not exists:
            raise HTTPException(
                status_code=404, detail={"detail": f"Rule '{rule_id}' not found.", "code": "RULE_NOT_FOUND"}
            )

        await redis.delete(key)
        return {"message": f"Monitoring rule '{rule_id}' deleted."}
    except HTTPException:
        raise
    except (RedisError, ConnectionError) as exc:
        logger.warning("delete_monitoring_rule failed (recoverable): %s", exc)
        raise HTTPException(
            status_code=503,
            detail={"detail": f"Monitoring rule delete unavailable: {exc}", "code": "SERVICE_UNAVAILABLE"},
        )


@router.get(
    "/monitoring/alerts",
    dependencies=[Depends(require_admin_permission("admin.monitoring"))],
)
async def list_monitoring_alerts(request: Request) -> dict:
    """List recent triggered monitoring alerts from Redis."""
    redis = getattr(request.app.state, "redis", None)
    if redis is None:
        return {"alerts": [], "total": 0}

    try:
        raw_entries = await redis.lrange("bayan:monitoring:alerts", 0, 49)
        alerts: list[dict] = []
        for entry in raw_entries:
            try:
                decoded = entry.decode() if isinstance(entry, bytes) else entry
                alerts.append(json.loads(decoded))
            except (json.JSONDecodeError, TypeError):
                continue

        total = await redis.llen("bayan:monitoring:alerts")
        return {"alerts": alerts, "total": total}
    except (RedisError, ConnectionError) as exc:
        logger.warning("list_monitoring_alerts failed (recoverable): %s", exc)
        return {"alerts": [], "total": 0}


# ── Reports ───────────────────────────────────────────────────────────────


@router.get(
    "/reports/types",
    response_model=ReportConfigOut,
    dependencies=[Depends(require_admin_permission("admin.monitoring", "admin.stats"))],
)
async def list_report_types(request: Request) -> ReportConfigOut:
    """List available report types and previously generated reports."""
    redis = getattr(request.app.state, "redis", None)
    generated_reports: list[dict] = []

    if redis is not None:
        try:
            raw_entries = await redis.lrange("bayan:reports:history", 0, 49)
            for entry in raw_entries:
                try:
                    decoded = entry.decode() if isinstance(entry, bytes) else entry
                    generated_reports.append(json.loads(decoded))
                except (json.JSONDecodeError, TypeError):
                    continue
        except (RedisError, ConnectionError, json.JSONDecodeError):
            pass

    return ReportConfigOut(
        report_types=_REPORT_TYPES,
        generated_reports=generated_reports,
    )


@router.post(
    "/reports/generate",
    dependencies=[Depends(require_admin_permission("admin.monitoring", "admin.stats"))],
)
async def generate_report(
    report_type: str,
    request: Request,
) -> dict:
    """Generate a report of the given type."""
    valid_types = [rt["type"] for rt in _REPORT_TYPES]
    if report_type not in valid_types:
        raise HTTPException(
            status_code=400, detail={"detail": f"Unknown report type. Valid: {valid_types}", "code": "BAD_REQUEST"}
        )

    try:
        factory = get_async_session_factory()
        report_data: dict = {"type": report_type, "generated_at": datetime.now(UTC).isoformat()}

        async with factory() as session:
            if report_type == "user_activity":
                result = await session.execute(
                    text(
                        "SELECT DATE(created_at) AS day, COUNT(*) AS cnt "
                        "FROM user_accounts "
                        "WHERE created_at > NOW() - INTERVAL '30 days' "
                        "GROUP BY day ORDER BY day"
                    ),
                )
                report_data["daily_registrations"] = [
                    {"date": r.day.isoformat() if r.day else None, "count": int(r.cnt)} for r in result.all()
                ]
                total = int((await session.execute(text("SELECT COUNT(*) FROM user_accounts"))).scalar() or 0)
                report_data["total_users"] = total

            elif report_type == "book_catalog":
                result = await session.execute(
                    text("SELECT status, COUNT(*) AS cnt FROM books GROUP BY status ORDER BY cnt DESC"),
                )
                report_data["by_status"] = [{"status": r.status, "count": int(r.cnt)} for r in result.all()]
                total = int((await session.execute(text("SELECT COUNT(*) FROM books"))).scalar() or 0)
                report_data["total_books"] = total

            elif report_type == "ingestion_performance":
                result = await session.execute(
                    text(
                        "SELECT status, COUNT(*) AS cnt, "
                        "AVG(EXTRACT(EPOCH FROM (COALESCE(completed_at, NOW()) - created_at))) AS avg_duration_s "
                        "FROM book_ingestion_jobs GROUP BY status"
                    ),
                )
                report_data["pipeline_stats"] = [
                    {
                        "status": r.status,
                        "count": int(r.cnt),
                        "avg_duration_seconds": round(float(r.avg_duration_s), 2) if r.avg_duration_s else None,
                    }
                    for r in result.all()
                ]

            elif report_type == "content_moderation":
                try:
                    result = await session.execute(
                        text("SELECT status, COUNT(*) AS cnt FROM review_reports GROUP BY status"),
                    )
                    report_data["reports_by_status"] = [{"status": r.status, "count": int(r.cnt)} for r in result.all()]
                except ProgrammingError:
                    report_data["reports_by_status"] = []

            elif report_type == "system_health_history":
                report_data["note"] = "Health history is generated on-demand from current system state."
                report_data["current_uptime_seconds"] = round(time.monotonic() - _MODULE_START_TIME, 2)

        redis = getattr(request.app.state, "redis", None)
        if redis is not None:
            try:
                history_entry = json.dumps(
                    {
                        "type": report_type,
                        "generated_at": report_data["generated_at"],
                        "summary": f"Report '{report_type}' generated successfully",
                    }
                )
                await redis.lpush("bayan:reports:history", history_entry)
                await redis.ltrim("bayan:reports:history", 0, 99)
            except (RedisError, ConnectionError):
                pass

        return {"message": f"Report '{report_type}' generated.", "report": report_data}
    except HTTPException:
        raise
    except (OperationalError, ProgrammingError) as exc:
        logger.warning("generate_report failed (recoverable): %s", exc)
        return {"message": f"Report generation unavailable: {exc}", "report": None}
