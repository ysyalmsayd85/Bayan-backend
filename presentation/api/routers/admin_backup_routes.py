"""presentation/api/routers/admin_backup_routes.py.

Backup management endpoints — status, create, restore, toggle auto, download.
Extracted from admin_system_router.py (1725-line god object) in Stage 2.3.
"""

from __future__ import annotations

import asyncio
import json
import logging
import os
import re
from datetime import UTC, datetime
from pathlib import Path

from fastapi import APIRouter, Depends, HTTPException, Request
from redis.exceptions import RedisError

from presentation.api.auth import require_admin_permission
from presentation.api.schemas.admin_system import BackupRequestIn, BackupStatusOut

logger = logging.getLogger("bayan.api.admin_backup")

router = APIRouter(
    tags=["admin-system"],
)

# SECURITY: Pattern to validate backup filenames and prevent path traversal
BACKUP_NAME_PATTERN = re.compile(r"^[a-zA-Z0-9._-]+\.(dump|sql|pgdump)$")


def validate_backup_name(name: str) -> str:
    """Validate backup filename to prevent path traversal."""
    if not BACKUP_NAME_PATTERN.match(name):
        raise ValueError(f"Invalid backup name: {name}")
    return name


def _get_backup_dir() -> str:
    return os.environ.get("BACKUP_DIR", "./backups")


def _parse_database_url() -> dict[str, str]:
    from config.settings import get_settings

    settings = get_settings()
    url = settings.DATABASE_URL
    without_driver = url.split("://", 1)[1] if "://" in url else url
    auth_host = without_driver.split("@", 1)
    if len(auth_host) == 2:
        auth, host_db = auth_host
        user = auth.split(":")[0]
        password = auth.split(":")[1] if ":" in auth else ""
    else:
        user = ""
        password = ""
        host_db = auth_host[0]

    host_port = host_db.split("/", 1)
    host = host_port[0].split(":")[0]
    port = host_port[0].split(":")[1] if ":" in host_port[0] else "5432"
    database = host_port[1] if len(host_port) > 1 else ""

    return {"user": user, "password": password, "host": host, "port": port, "database": database}


@router.get("/backup/status", response_model=BackupStatusOut)
async def backup_status(
    request: Request,
    _admin: None = Depends(require_admin_permission("admin.backup")),
) -> BackupStatusOut:
    """Get backup status and list available backups."""
    backup_dir = _get_backup_dir()
    redis = getattr(request.app.state, "redis", None)

    auto_backup_enabled = False
    backup_frequency: str | None = None
    last_backup: str | None = None
    backup_size_mb_val: float | None = None
    backup_location_val: str | None = None

    if redis is not None:
        try:
            auto_val = await redis.get("bayan:backup:auto_enabled")
            if auto_val:
                auto_backup_enabled = auto_val.decode() == "true" if isinstance(auto_val, bytes) else auto_val == "true"
            freq_val = await redis.get("bayan:backup:frequency")
            if freq_val:
                backup_frequency = freq_val.decode() if isinstance(freq_val, bytes) else freq_val
        except (RedisError, ConnectionError):
            pass

    available_backups: list[dict] = []
    if Path(backup_dir).is_dir():
        for fpath in sorted(Path(backup_dir).iterdir(), reverse=True):
            fname = fpath.name
            if fname.endswith(".dump") or fname.endswith(".sql") or fname.endswith(".pgdump"):
                fpath = Path(backup_dir) / fname
                stat_result = fpath.stat()
                size_mb = round(stat_result.st_size / (1024 * 1024), 2)
                mtime = datetime.fromtimestamp(stat_result.st_mtime, tz=UTC).isoformat()
            available_backups.append(
                {
                    "name": fname,
                    "size_mb": size_mb,
                    "created_at": mtime,
                }
            )
            if last_backup is None:
                last_backup = mtime
                backup_size_mb_val = size_mb
                backup_location_val = str(fpath)

    return BackupStatusOut(
        last_backup=last_backup,
        backup_size_mb=backup_size_mb_val,
        backup_location=backup_location_val,
        auto_backup_enabled=auto_backup_enabled,
        backup_frequency=backup_frequency,
        available_backups=available_backups,
    )


@router.post("/backup/create")
async def create_backup(
    payload: BackupRequestIn | None = None,
    request: Request = None,  # type: ignore[assignment]
    _admin: None = Depends(require_admin_permission("admin.backup")),
) -> dict:
    """Trigger a new database backup using pg_dump."""
    try:
        backup_dir = _get_backup_dir()
        os.makedirs(backup_dir, exist_ok=True)

        db_params = _parse_database_url()
        backup_name = (
            payload.backup_name
            if payload and payload.backup_name
            else f"bayan_backup_{datetime.now(UTC).strftime('%Y%m%d_%H%M%S')}.dump"
        )

        # SECURITY: Validate backup name to prevent path traversal
        validate_backup_name(backup_name)

        backup_path = os.path.join(backup_dir, backup_name)

        env = os.environ.copy()
        env["PGPASSWORD"] = db_params["password"]

        proc = await asyncio.create_subprocess_exec(
            "pg_dump",
            "-h",
            db_params["host"],
            "-p",
            db_params["port"],
            "-U",
            db_params["user"],
            "-d",
            db_params["database"],
            "-F",
            "c",
            "-f",
            backup_path,
            stdout=asyncio.subprocess.PIPE,
            stderr=asyncio.subprocess.PIPE,
            env=env,
        )
        _stdout, stderr = await proc.communicate()

        if proc.returncode != 0:
            error_msg = stderr.decode().strip() if stderr else "Unknown pg_dump error"
            logger.error("pg_dump failed: %s", error_msg)
            return {"success": False, "message": f"Backup failed: {error_msg}"}

        size_mb = round(os.path.getsize(backup_path) / (1024 * 1024), 2) if os.path.exists(backup_path) else 0

        redis = getattr(request.app.state, "redis", None)
        if redis is not None:
            try:
                log_entry = json.dumps(
                    {
                        "actor": "admin",
                        "action": "backup_created",
                        "target": backup_name,
                        "timestamp": datetime.now(UTC).isoformat(),
                        "details": {"size_mb": size_mb, "path": backup_path},
                    }
                )
                await redis.lpush("bayan:admin_change_log", log_entry)
                await redis.ltrim("bayan:admin_change_log", 0, 999)
            except (RedisError, ConnectionError):
                pass

        logger.warning("Backup created: %s (%.2f MB)", backup_name, size_mb)
        return {
            "success": True,
            "message": f"Backup '{backup_name}' created ({size_mb} MB).",
            "backup_name": backup_name,
            "size_mb": size_mb,
        }
    except (OSError, ValueError) as exc:
        logger.error("create_backup failed: %s", exc)
        return {"success": False, "message": f"Backup failed: {type(exc).__name__}"}


@router.post(
    "/backup/restore/{backup_name}",
    dependencies=[
        Depends(require_admin_permission("admin.backup")),
        Depends(require_admin_permission("permission.assign")),
    ],
)
async def restore_backup(
    backup_name: str,
    request: Request,
) -> dict:
    """Restore database from a backup using pg_restore."""
    # SECURITY: Validate backup name to prevent path traversal
    validate_backup_name(backup_name)

    backup_dir = _get_backup_dir()
    backup_path = os.path.join(backup_dir, backup_name)

    if not os.path.isfile(backup_path):
        raise HTTPException(
            status_code=404, detail={"detail": f"Backup '{backup_name}' not found.", "code": "BACKUP_NOT_FOUND"}
        )

    try:
        db_params = _parse_database_url()

        env = os.environ.copy()
        env["PGPASSWORD"] = db_params["password"]

        proc = await asyncio.create_subprocess_exec(
            "pg_restore",
            "-h",
            db_params["host"],
            "-p",
            db_params["port"],
            "-U",
            db_params["user"],
            "-d",
            db_params["database"],
            "--clean",
            "--if-exists",
            backup_path,
            stdout=asyncio.subprocess.PIPE,
            stderr=asyncio.subprocess.PIPE,
            env=env,
        )
        _stdout, stderr = await proc.communicate()

        if proc.returncode != 0:
            error_msg = stderr.decode().strip() if stderr else "Unknown pg_restore error"
            logger.error("pg_restore failed: %s", error_msg)
            return {"success": False, "message": f"Restore failed: {error_msg}"}

        redis = getattr(request.app.state, "redis", None)
        if redis is not None:
            try:
                log_entry = json.dumps(
                    {
                        "actor": "admin",
                        "action": "backup_restored",
                        "target": backup_name,
                        "timestamp": datetime.now(UTC).isoformat(),
                        "details": {"path": backup_path},
                    }
                )
                await redis.lpush("bayan:admin_change_log", log_entry)
                await redis.ltrim("bayan:admin_change_log", 0, 999)
            except (RedisError, ConnectionError):
                pass

        logger.warning("Backup restored: %s", backup_name)
        return {"success": True, "message": f"Database restored from '{backup_name}'."}
    except HTTPException:
        raise
    except (OSError, ValueError) as exc:
        logger.error("restore_backup failed: %s", exc)
        return {"success": False, "message": f"Restore failed: {type(exc).__name__}"}


@router.post("/backup/toggle-auto")
async def toggle_auto_backup(
    request: Request,
    _admin: None = Depends(require_admin_permission("admin.backup")),
) -> dict:
    """Enable or disable automatic backups."""
    redis = getattr(request.app.state, "redis", None)
    if redis is None:
        raise HTTPException(status_code=503, detail={"detail": "Redis is not available.", "code": "REDIS_UNAVAILABLE"})

    try:
        current = await redis.get("bayan:backup:auto_enabled")
        current_enabled = False
        if current:
            current_enabled = current.decode() == "true" if isinstance(current, bytes) else current == "true"

        new_state = not current_enabled
        await redis.set("bayan:backup:auto_enabled", "true" if new_state else "false")

        action = "enabled" if new_state else "disabled"
        logger.warning("Auto-backup %s by admin", action)

        log_entry = json.dumps(
            {
                "actor": "admin",
                "action": f"auto_backup_{action}",
                "target": "backup_system",
                "timestamp": datetime.now(UTC).isoformat(),
                "details": {"enabled": new_state},
            }
        )
        await redis.lpush("bayan:admin_change_log", log_entry)
        await redis.ltrim("bayan:admin_change_log", 0, 999)

        return {"message": f"Auto-backup is now {action}.", "enabled": new_state}
    except (RedisError, ConnectionError) as exc:
        logger.error("toggle_auto_backup failed: %s", exc)
        raise HTTPException(
            status_code=500, detail={"detail": "Failed to toggle auto-backup.", "code": "INTERNAL_ERROR"}
        )


@router.get("/backup/download/{backup_name}")
async def download_backup(
    backup_name: str,
    _admin: None = Depends(require_admin_permission("admin.backup")),
):
    """Download a backup file."""
    # SECURITY: Validate backup name to prevent path traversal
    validate_backup_name(backup_name)

    backup_dir = _get_backup_dir()
    backup_path = os.path.join(backup_dir, backup_name)

    if not os.path.isfile(backup_path):
        raise HTTPException(
            status_code=404, detail={"detail": f"Backup '{backup_name}' not found.", "code": "BACKUP_NOT_FOUND"}
        )

    from fastapi.responses import FileResponse

    return FileResponse(
        path=backup_path,
        filename=backup_name,
        media_type="application/octet-stream",
    )
