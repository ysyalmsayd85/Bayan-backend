"""Automated backup system for PostgreSQL database.

Provides scheduled backup creation, retention management, and restore capabilities.
Integrates with the worker process for background backup operations.
"""

from __future__ import annotations

import asyncio
import logging
import os
import re
from datetime import UTC, datetime
from pathlib import Path

from sqlalchemy.engine.url import make_url

logger = logging.getLogger(__name__)

# libpq SSL modes accepted by ``PGSSLMODE`` for pg_dump/pg_restore/psql.
_LIBPQ_SSL_MODES = frozenset({"disable", "allow", "prefer", "require", "verify-ca", "verify-full"})


def _normalize_sslmode(raw: object) -> str | None:
    """Translate a URL query parameter into a libpq ``PGSSLMODE`` value.

    ``DATABASE_URL`` may carry SSL intent as ``sslmode=require`` (libpq),
    ``ssl=require`` (asyncpg), or a boolean such as ``ssl=true``.  Only the
    forms libpq understands can be forwarded to the CLI tools via
    ``PGSSLMODE``; anything unrecognised is dropped so libpq falls back to its
    own default instead of failing on an invalid mode.
    """
    if raw is None:
        return None
    value = str(raw).strip().lower()
    if value in ("true", "1", "yes", "on"):
        return "require"
    if value in ("false", "0", "no", "off"):
        return "disable"
    return value if value in _LIBPQ_SSL_MODES else None


# SECURITY: Pattern to validate backup filenames (matches admin_system_router.py)
BACKUP_NAME_PATTERN = re.compile(r"^[a-zA-Z0-9._-]+\.(dump|sql|pgdump)$")


def validate_backup_name(name: str) -> str:
    """Validate backup filename to prevent path traversal.

    Parameters
    ----------
    name:
        The backup filename to validate.

    Returns
    -------
    str
        The validated filename (unchanged).

    Raises
    ------
    ValueError
        If the filename contains invalid characters.

    """
    if not BACKUP_NAME_PATTERN.match(name):
        raise ValueError(
            f"Invalid backup name: {name!r}. "
            "Must be alphanumeric with dots, hyphens, or underscores, "
            "ending with .dump, .sql, or .pgdump."
        )
    return name


class BackupAdapter:
    """Automated backup system with scheduling and retention.

    Parameters
    ----------
    backup_dir:
        Directory where backups are stored.
    database_url:
        PostgreSQL connection URL.
    retention_days:
        Number of days to keep backups before cleanup.

    """

    def __init__(
        self,
        backup_dir: str,
        database_url: str,
        retention_days: int = 30,
    ):
        self.backup_dir = Path(backup_dir)
        self.backup_dir.mkdir(parents=True, exist_ok=True)
        self.database_url = database_url
        self.retention_days = retention_days
        self._parse_database_url()

    def _parse_database_url(self) -> None:
        """Parse ``DATABASE_URL`` into discrete libpq connection parameters.

        Uses SQLAlchemy's URL parser instead of ad-hoc string splitting: a
        provider DSN such as::

            postgresql://user:pass@ep-x.eu-central-1.aws.neon.tech/neondb?sslmode=require

        must yield ``dbname=neondb`` — the naive ``rsplit("/")`` approach used
        to keep the ``?sslmode=require`` query string attached to the database
        name, so ``pg_dump -d neondb?sslmode=require`` failed with
        ``invalid connection option "neondb?sslmode"`` and every scheduled
        backup aborted.
        """
        try:
            url = make_url(self.database_url)
        except Exception as exc:  # surface any parse failure as ValueError
            raise ValueError(f"Invalid DATABASE_URL for backup adapter: {exc}") from exc

        self._db_host = url.host or "localhost"
        self._db_port = str(url.port or 5432)
        self._db_user = url.username or ""
        self._db_password = url.password or ""
        self._db_name = url.database or ""

        if not self._db_name:
            raise ValueError("DATABASE_URL has no database name; cannot run pg_dump.")

        query = dict(url.query) if url.query else {}
        self._sslmode = _normalize_sslmode(query.get("sslmode") or query.get("ssl") or query.get("ssl_mode"))

    def _connection_env(self) -> dict[str, str]:
        """Return a subprocess environment carrying credentials and SSL mode.

        The password and SSL mode are passed via ``PGPASSWORD``/``PGSSLMODE``
        rather than the command line so they never appear in ``ps`` output.
        """
        env = os.environ.copy()
        if self._db_password:
            env["PGPASSWORD"] = self._db_password
        if self._sslmode:
            env["PGSSLMODE"] = self._sslmode
        return env

    async def create_backup(self, name: str | None = None) -> Path:
        """Create a new database backup.

        Parameters
        ----------
        name:
            Optional custom backup name. If not provided, auto-generates
            a timestamped name.

        Returns
        -------
        Path
            Path to the created backup file.

        Raises
        ------
        ValueError
            If the provided name is invalid.
        RuntimeError
            If the backup process fails.

        """
        if name is None:
            name = f"bayan_backup_{datetime.now(UTC).strftime('%Y%m%d_%H%M%S')}.dump"

        # SECURITY: Validate backup name
        validate_backup_name(name)

        backup_path = self.backup_dir / name
        logger.info("[Backup] Creating backup: %s", name)

        env = self._connection_env()

        cmd = [
            "pg_dump",
            "-h",
            self._db_host,
            "-p",
            self._db_port,
            "-U",
            self._db_user,
            "-d",
            self._db_name,
            "-F",
            "c",  # Custom format
            "-f",
            str(backup_path),
        ]

        try:
            process = await asyncio.create_subprocess_exec(
                *cmd,
                stdout=asyncio.subprocess.PIPE,
                stderr=asyncio.subprocess.PIPE,
                env=env,
            )
            _stdout, stderr = await process.communicate()

            if process.returncode != 0:
                error_msg = stderr.decode().strip() if stderr else "Unknown error"
                logger.error("[Backup] pg_dump failed: %s", error_msg)
                raise RuntimeError(f"Backup failed: {error_msg}")

            # M-8: a non-zero exit code is not enough — pg_dump can truncate or
            # be killed leaving a 0-byte / partial archive that reports success.
            # Verify the archive is parseable before declaring the backup good.
            if not await self.verify_backup(backup_path):
                error_msg = "archive failed integrity verification"
                logger.error("[Backup] %s: %s", error_msg, name)
                if backup_path.exists():
                    backup_path.unlink()
                raise RuntimeError(f"Backup failed: {error_msg}")

            size_mb = backup_path.stat().st_size / (1024 * 1024)
            logger.info(
                "[Backup] Backup created successfully: %s (%.2f MB)",
                name,
                size_mb,
            )
            return backup_path

        except OSError as exc:
            logger.error("[Backup] Failed to create backup: %s", exc)
            # Clean up partial file
            if backup_path.exists():
                backup_path.unlink()
            raise

    async def _active_connection_count(self) -> int | None:
        """Return the number of connections currently open against the DB.

        Returns ``None`` when the count cannot be determined (psql missing,
        auth failure, non-numeric output) — callers must treat that as
        "unknown" and fail closed.
        """
        env = self._connection_env()
        cmd = [
            "psql",
            "-h",
            self._db_host,
            "-p",
            self._db_port,
            "-U",
            self._db_user,
            "-d",
            self._db_name,
            "-tA",
            "-c",
            "SELECT count(*) FROM pg_stat_activity",
        ]
        try:
            process = await asyncio.create_subprocess_exec(
                *cmd,
                stdout=asyncio.subprocess.PIPE,
                stderr=asyncio.subprocess.PIPE,
                env=env,
            )
            stdout, stderr = await process.communicate()
            if process.returncode != 0:
                error_msg = stderr.decode().strip() if stderr else "Unknown error"
                logger.error("[Backup] Active-connection check failed: %s", error_msg)
                return None
            return int(stdout.decode().strip())
        except (OSError, ValueError) as exc:
            logger.error("[Backup] Active-connection check unavailable: %s", exc)
            return None

    async def restore_backup(self, backup_path: Path, *, force: bool = False) -> bool:
        """Restore database from a backup.

        Parameters
        ----------
        backup_path:
            Path to the backup file to restore.
        force:
            When *False* (default), restore is refused if any connections other
            than this check are active against the database (M-9).  Pass
            ``force=True`` to bypass the guard for a maintenance window.

        Returns
        -------
        bool
            True if restore succeeded, False otherwise.

        Raises
        ------
        FileNotFoundError
            If the backup file doesn't exist.

        """
        if not backup_path.exists():
            raise FileNotFoundError(f"Backup not found: {backup_path}")

        # M-9: refuse to clobber a live database unless explicitly forced.
        # pg_restore --clean drops/recreates objects, so other active
        # connections mean dependent processes are still talking to a DB
        # we are about to wipe underneath them.
        if not force:
            active = await self._active_connection_count()
            if active is None:
                logger.error("[Backup] Restore aborted: cannot verify active connections. Pass force=True to override.")
                return False
            if active > 1:
                logger.error(
                    "[Backup] Restore aborted: %d active connection(s) to the database. Pass force=True to override.",
                    active,
                )
                return False

        logger.warning("[Backup] Restoring from: %s", backup_path.name)

        env = self._connection_env()

        cmd = [
            "pg_restore",
            "-h",
            self._db_host,
            "-p",
            self._db_port,
            "-U",
            self._db_user,
            "-d",
            self._db_name,
            "--clean",
            "--if-exists",
            str(backup_path),
        ]

        try:
            process = await asyncio.create_subprocess_exec(
                *cmd,
                stdout=asyncio.subprocess.PIPE,
                stderr=asyncio.subprocess.PIPE,
                env=env,
            )
            _stdout, stderr = await process.communicate()

            if process.returncode != 0:
                error_msg = stderr.decode().strip() if stderr else "Unknown error"
                # Warnings do not set a non-zero exit code; a non-zero code
                # means the restore genuinely failed. Report it truthfully.
                logger.error("[Backup] pg_restore failed: %s", error_msg)
                return False

            logger.info("[Backup] Restore completed successfully")
            return True

        except OSError as exc:
            logger.error("[Backup] Failed to restore backup: %s", exc)
            return False

    async def verify_backup(self, backup_path: Path) -> bool:
        """Validate the integrity of a backup archive without touching the DB.

        Runs :code:`pg_restore --list` which reads the archive header (for
        custom/pgdump formats) without requiring a live database connection.
        This guards against truncating/corrupt/incomplete backups produced by
        a hanging or killed ``pg_dump``.

        Parameters
        ----------
        backup_path:
            Path to the backup file to verify.

        Returns
        -------
        bool
            True if the archive is readable, False otherwise.

        """
        if not backup_path.exists():
            logger.error("[Backup] Cannot verify missing backup: %s", backup_path)
            return False

        # M-8: an empty dump (truncated or killed pg_dump) can never restore,
        # so reject it before even attempting pg_restore --list.
        if backup_path.stat().st_size <= 0:
            logger.error("[Backup] Cannot verify empty backup: %s", backup_path.name)
            return False

        logger.info("[Backup] Verifying backup integrity: %s", backup_path.name)
        try:
            process = await asyncio.create_subprocess_exec(
                "pg_restore",
                "--list",
                str(backup_path),
                stdout=asyncio.subprocess.PIPE,
                stderr=asyncio.subprocess.PIPE,
            )
            _stdout, stderr = await process.communicate()

            if process.returncode != 0:
                error_msg = stderr.decode().strip() if stderr else "Unknown error"
                logger.error("[Backup] Integrity check failed for %s: %s", backup_path.name, error_msg)
                return False

            logger.info("[Backup] Integrity check passed for %s", backup_path.name)
            return True
        except OSError as exc:
            logger.error("[Backup] Integrity check error for %s: %s", backup_path.name, exc)
            return False

    async def cleanup_old_backups(self) -> int:
        """Remove backups older than retention period.

        Returns
        -------
        int
            Number of backups removed.

        """
        from datetime import timedelta

        cutoff = datetime.now(UTC) - timedelta(days=self.retention_days)
        removed = 0

        for backup_file in self.backup_dir.glob("*.dump"):
            try:
                mtime = datetime.fromtimestamp(backup_file.stat().st_mtime, tz=UTC)
                if mtime < cutoff:
                    backup_file.unlink()
                    removed += 1
                    logger.info("[Backup] Removed old backup: %s", backup_file.name)
            except OSError as exc:
                logger.warning("[Backup] Failed to remove %s: %s", backup_file.name, exc)

        for backup_file in self.backup_dir.glob("*.pgdump"):
            try:
                mtime = datetime.fromtimestamp(backup_file.stat().st_mtime, tz=UTC)
                if mtime < cutoff:
                    backup_file.unlink()
                    removed += 1
                    logger.info("[Backup] Removed old backup: %s", backup_file.name)
            except OSError as exc:
                logger.warning("[Backup] Failed to remove %s: %s", backup_file.name, exc)

        if removed > 0:
            logger.info("[Backup] Cleaned up %d old backups", removed)

        return removed

    def list_backups(self) -> list[dict]:
        """List all available backups.

        Returns
        -------
        list[dict]
            List of backup info dictionaries.

        """
        backups = []

        for pattern in ["*.dump", "*.pgdump", "*.sql"]:
            for backup_file in sorted(self.backup_dir.glob(pattern), reverse=True):
                stat = backup_file.stat()
                backups.append(
                    {
                        "name": backup_file.name,
                        "size_mb": round(stat.st_size / (1024 * 1024), 2),
                        "created_at": datetime.fromtimestamp(stat.st_mtime, tz=UTC).isoformat(),
                    }
                )

        return backups

    async def scheduled_backup_loop(
        self,
        interval_hours: int = 6,
        max_backups: int = 10,
    ) -> None:
        """Background loop for automated backups.

        Parameters
        ----------
        interval_hours:
            Hours between backups.
        max_backups:
            Maximum number of backups to keep.

        """
        logger.info(
            "[Backup] Starting scheduled backup loop (every %d hours)",
            interval_hours,
        )

        while True:
            try:
                # Create backup
                await self.create_backup()

                # Cleanup old backups
                await self.cleanup_old_backups()

                # Enforce max backups limit
                backups = self.list_backups()
                if len(backups) > max_backups:
                    for old_backup in backups[max_backups:]:
                        old_path = self.backup_dir / old_backup["name"]
                        if old_path.exists():
                            old_path.unlink()
                            logger.info(
                                "[Backup] Removed excess backup: %s",
                                old_backup["name"],
                            )

            except OSError as exc:
                logger.error("[Backup] Scheduled backup failed: %s", exc)

            # Wait for next interval
            await asyncio.sleep(interval_hours * 3600)
