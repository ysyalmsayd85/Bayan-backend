"""Phase 6/7 — Process archive ingestion jobs (zip / tar / tgz / tar.gz).

application/use_cases/process_archive_job_use_case.py
──────────────────────────────────────────────────────────────────────────────
Downloads an archive from R2, extracts entries one by one with
safety limits, uploads each valid entry back to R2 as a new file,
and creates child ingestion jobs linked to the parent archive job.

Supported formats: zip, tar, tgz, tar.gz (auto-detected via extension).
"""

from __future__ import annotations

import contextlib
import logging
import os
import tarfile
import tempfile
import uuid
import zipfile
from dataclasses import dataclass

from application.ports.external.file_storage_port import FileStoragePort
from application.ports.repositories.ingestion_job_repo import IngestionJobRepo
from shared.result import Ok, Result

logger = logging.getLogger(__name__)

_ALLOWED_BOOK_EXTENSIONS: frozenset[str] = frozenset(
    {"pdf", "epub", "mobi", "azw", "azw3", "djvu", "fb2", "txt", "docx", "cbz", "cbr"}
)

_NESTED_ARCHIVE_EXTS: frozenset[str] = frozenset(
    {"zip", "tar", "tgz", "tar.gz", "rar", "7z", "gz", "bz2", "xz"},
)

_ALLOWED_ARCHIVE_TYPES: frozenset[str] = frozenset({"zip", "tar", "tgz", "tar.gz"})

_READ_CHUNK = 1024 * 1024  # 1 MiB per read during entry extraction


class _EntryTooLargeError(Exception):
    """Raised when a single archive entry exceeds the per-entry byte cap."""


def _get_extension(filename: str) -> str:
    if "." not in filename:
        return ""
    lower = filename.lower().strip()
    if lower.endswith(".tar.gz"):
        return "tar.gz"
    return lower.rsplit(".", 1)[-1]


@dataclass(slots=True, kw_only=True)
class ArchiveProcessingStats:
    total_entries: int = 0
    skipped: int = 0
    rejected_nested: int = 0
    uploaded: int = 0
    failed: int = 0


class ProcessArchiveJobUseCase:
    """Download an archive from R2, extract entries, upload and link them."""

    def __init__(
        self,
        ingestion_job_repo: IngestionJobRepo,
        file_storage: FileStoragePort,
    ) -> None:
        self._ingestion_job_repo = ingestion_job_repo
        self._file_storage = file_storage

    async def __call__(
        self,
        archive_job_id: str,
        *,
        max_uncompressed_bytes: int = 8 * 1_073_741_824,
        max_entries: int = 1000,
        max_compression_ratio: int = 100,
        max_entry_bytes: int = 100 * 1024 * 1024,
    ) -> Result[ArchiveProcessingStats, str]:
        """Process a pending archive job.

        Parameters
        ----------
        archive_job_id:
            UUID of the ``kind='archive'`` ingestion job.
        max_uncompressed_bytes:
            Maximum total uncompressed size across all entries (default 8 GB).
        max_entries:
            Maximum number of book entries allowed in the archive.
        max_compression_ratio:
            Maximum ratio of uncompressed / compressed size per entry
            (zip-bomb protection; zip only).
        max_entry_bytes:
            Maximum uncompressed size of a single entry (default 100 MiB).
        """
        fetch = await self._ingestion_job_repo.get_by_id(archive_job_id)
        if fetch.is_err():
            return Result.err("Internal error fetching archive job")
        job = fetch.unwrap()
        if job is None:
            return Result.err("Archive job not found")
        if job["status"] != "pending":
            return Result.err(f"Cannot process archive job in status '{job['status']}'")
        if job.get("kind") != "archive":
            return Result.err(f"Job {archive_job_id} is not an archive job")

        object_key = job["object_key"]
        archive_type = _get_extension(job.get("original_filename", ""))
        if archive_type not in _ALLOWED_ARCHIVE_TYPES:
            await self._fail_job(
                archive_job_id,
                f"Unsupported archive type '{archive_type}'",
            )
            return Result.err(f"Unsupported archive type '{archive_type}'")

        await self._ingestion_job_repo.update_status(
            archive_job_id,
            status="processing",
        )

        stats = ArchiveProcessingStats()
        child_jobs: list[dict] = []
        accumulated_uncompressed = 0
        tmp_path: str | None = None

        try:
            tmp = tempfile.NamedTemporaryFile(delete=False, suffix=f".{archive_type}")
            tmp_path = tmp.name
            tmp.close()

            dl_result = await self._file_storage.download_to_path(
                object_key,
                tmp_path,
            )
            if dl_result.is_err():
                await self._fail_job(
                    archive_job_id,
                    f"Failed to download archive: {dl_result.unwrap_err().name}",
                )
                return Result.err("Failed to download archive")

            compressed_size = os.path.getsize(tmp_path)
            if archive_type == "zip":
                result = await self._process_zip(
                    tmp_path,
                    archive_job_id,
                    stats,
                    child_jobs,
                    accumulated_uncompressed,
                    max_uncompressed_bytes,
                    max_entries,
                    max_compression_ratio,
                    max_entry_bytes,
                    tenant_id=job.get("tenant_id"),
                )
            else:
                result = await self._process_tar(
                    tmp_path,
                    archive_job_id,
                    stats,
                    child_jobs,
                    accumulated_uncompressed,
                    max_uncompressed_bytes,
                    max_entries,
                    compressed_size,
                    max_entry_bytes,
                    tenant_id=job.get("tenant_id"),
                )
            if result.is_err():
                return result  # type: ignore[return-value]

            if child_jobs:
                save_result = await self._ingestion_job_repo.save_batch(child_jobs)
                if save_result.is_err():
                    await self._fail_job(
                        archive_job_id,
                        f"Failed to save child jobs: {save_result.unwrap_err().name}",
                    )
                    return Result.err("Failed to save child jobs")
                logger.info(
                    "[ArchiveExtract] saved %d child jobs for archive=%s",
                    len(child_jobs),
                    archive_job_id,
                )

            await self._ingestion_job_repo.update_status(
                archive_job_id,
                status="published",
            )

        except Exception as exc:
            logger.error(
                "[ArchiveExtract] unexpected error archive=%s: %s",
                archive_job_id,
                exc,
                exc_info=True,
            )
            with contextlib.suppress(Exception):
                await self._fail_job(
                    archive_job_id,
                    f"Unexpected error: {exc}",
                )
            return Result.err(f"Unexpected error: {exc}")
        finally:
            if tmp_path and os.path.exists(tmp_path):
                try:
                    os.unlink(tmp_path)
                except Exception as exc:
                    logger.warning(
                        "[ArchiveExtract] failed to clean up %s: %s",
                        tmp_path,
                        exc,
                    )

        return Ok(stats)

    async def _process_zip(
        self,
        tmp_path: str,
        archive_job_id: str,
        stats: ArchiveProcessingStats,
        child_jobs: list[dict],
        accumulated_uncompressed: int,
        max_uncompressed_bytes: int,
        max_entries: int,
        max_compression_ratio: int,
        max_entry_bytes: int,
        tenant_id: str | None = None,
    ) -> Result[None, str]:
        with zipfile.ZipFile(tmp_path, "r") as zf:
            all_infos = zf.infolist()
            entry_infos = [info for info in all_infos if not info.is_dir()]

            if len(entry_infos) > max_entries:
                await self._fail_job(
                    archive_job_id,
                    f"Archive exceeds maximum entry count: {len(entry_infos)} > {max_entries}",
                )
                return Result.err("Archive exceeds max entries")

            for info in entry_infos:
                stats.total_entries += 1
                entry_name = info.filename
                basename = os.path.basename(entry_name)
                ext = _get_extension(basename)

                if ext in _NESTED_ARCHIVE_EXTS:
                    stats.rejected_nested += 1
                    logger.warning(
                        "[ArchiveExtract] rejecting nested archive entry=%s",
                        entry_name,
                    )
                    continue

                if ext not in _ALLOWED_BOOK_EXTENSIONS:
                    stats.skipped += 1
                    logger.debug(
                        "[ArchiveExtract] skipped entry=%s (ext=%s)",
                        entry_name,
                        ext,
                    )
                    continue

                compressed = info.compress_size or info.file_size
                if compressed > 0 and info.file_size / compressed > max_compression_ratio:
                    await self._fail_job(
                        archive_job_id,
                        f"Entry '{entry_name}' exceeds max compression ratio "
                        f"({info.file_size / compressed:.1f}:1 > "
                        f"{max_compression_ratio}:1)",
                    )
                    return Result.err("Entry exceeds max compression ratio")

                accumulated_uncompressed += info.file_size
                if accumulated_uncompressed > max_uncompressed_bytes:
                    await self._fail_job(
                        archive_job_id,
                        f"Archive exceeds maximum uncompressed size of {max_uncompressed_bytes} bytes",
                    )
                    return Result.err("Archive exceeds max uncompressed size")

                try:
                    with zf.open(info, "r") as entry_stream:
                        entry_parts: list[bytes] = []
                        entry_total = 0
                        while True:
                            chunk = entry_stream.read(_READ_CHUNK)
                            if not chunk:
                                break
                            entry_total += len(chunk)
                            if entry_total > max_entry_bytes:
                                raise _EntryTooLargeError(entry_name)
                            entry_parts.append(chunk)
                    entry_data = b"".join(entry_parts)
                except _EntryTooLargeError:
                    stats.failed += 1
                    logger.error(
                        "[ArchiveExtract] entry=%s exceeds per-entry cap of %d bytes",
                        entry_name,
                        max_entry_bytes,
                    )
                    continue
                except Exception as exc:
                    stats.failed += 1
                    logger.error(
                        "[ArchiveExtract] failed to read entry=%s: %s",
                        entry_name,
                        exc,
                    )
                    continue

                entry_uuid = uuid.uuid4().hex
                entry_object_key = f"books/incoming/{entry_uuid}/{basename}"

                upload_result = await self._file_storage.save_file(
                    file_data=entry_data,
                    extension=ext,
                    object_key=entry_object_key,
                )
                if upload_result.is_err():
                    stats.failed += 1
                    upload_err = upload_result.unwrap_err()
                    logger.error(
                        "[ArchiveExtract] failed to upload entry=%s: %s",
                        entry_name,
                        getattr(upload_err, "name", upload_err),
                    )
                    continue

                entry_dir = os.path.dirname(entry_name)
                classification_hint = entry_dir if entry_dir and entry_dir not in ("", ".") else None

                child_jobs.append(
                    {
                        "id": uuid.uuid4().hex,
                        "tenant_id": tenant_id,
                        "object_key": entry_object_key,
                        "original_filename": basename,
                        "size_bytes": info.file_size,
                        "status": "pending",
                        "kind": "file",
                        "parent_job_id": archive_job_id,
                        "classification_hint": classification_hint,
                    }
                )
                stats.uploaded += 1

        return Ok(None)

    async def _process_tar(
        self,
        tmp_path: str,
        archive_job_id: str,
        stats: ArchiveProcessingStats,
        child_jobs: list[dict],
        accumulated_uncompressed: int,
        max_uncompressed_bytes: int,
        max_entries: int,
        compressed_size: int,
        max_entry_bytes: int,
        tenant_id: str | None = None,
    ) -> Result[None, str]:
        try:
            tf = tarfile.open(tmp_path, "r:*")
        except tarfile.ReadError as exc:
            await self._fail_job(
                archive_job_id,
                f"Failed to open tar archive: {exc}",
            )
            return Result.err("Failed to open tar archive")

        try:
            seen_entries = 0
            for member in tf:
                if not member.isfile():
                    continue
                seen_entries += 1
                if seen_entries > max_entries:
                    await self._fail_job(
                        archive_job_id,
                        f"Archive exceeds maximum entry count: {seen_entries} > {max_entries}",
                    )
                    return Result.err("Archive exceeds max entries")

                stats.total_entries += 1
                entry_name = member.name
                basename = os.path.basename(entry_name)
                ext = _get_extension(basename)

                if ext in _NESTED_ARCHIVE_EXTS:
                    stats.rejected_nested += 1
                    logger.warning(
                        "[ArchiveExtract] rejecting nested archive entry=%s",
                        entry_name,
                    )
                    continue

                if ext not in _ALLOWED_BOOK_EXTENSIONS:
                    stats.skipped += 1
                    logger.debug(
                        "[ArchiveExtract] skipped entry=%s (ext=%s)",
                        entry_name,
                        ext,
                    )
                    continue

                accumulated_uncompressed += member.size
                if accumulated_uncompressed > max_uncompressed_bytes:
                    await self._fail_job(
                        archive_job_id,
                        f"Archive exceeds maximum uncompressed size of {max_uncompressed_bytes} bytes",
                    )
                    return Result.err("Archive exceeds max uncompressed size")

                try:
                    f = tf.extractfile(member)
                    if f is None:
                        stats.failed += 1
                        continue
                    try:
                        entry_parts: list[bytes] = []
                        entry_total = 0
                        while True:
                            chunk = f.read(_READ_CHUNK)
                            if not chunk:
                                break
                            entry_total += len(chunk)
                            if entry_total > max_entry_bytes:
                                raise _EntryTooLargeError(entry_name)
                            entry_parts.append(chunk)
                    finally:
                        f.close()
                    entry_data = b"".join(entry_parts)
                except _EntryTooLargeError:
                    stats.failed += 1
                    logger.error(
                        "[ArchiveExtract] entry=%s exceeds per-entry cap of %d bytes",
                        entry_name,
                        max_entry_bytes,
                    )
                    continue
                except Exception as exc:
                    stats.failed += 1
                    logger.error(
                        "[ArchiveExtract] failed to read tar entry=%s: %s",
                        entry_name,
                        exc,
                    )
                    continue

                entry_uuid = uuid.uuid4().hex
                entry_object_key = f"books/incoming/{entry_uuid}/{basename}"

                upload_result = await self._file_storage.save_file(
                    file_data=entry_data,
                    extension=ext,
                    object_key=entry_object_key,
                )
                if upload_result.is_err():
                    stats.failed += 1
                    upload_err = upload_result.unwrap_err()
                    logger.error(
                        "[ArchiveExtract] failed to upload entry=%s: %s",
                        entry_name,
                        getattr(upload_err, "name", upload_err),
                    )
                    continue

                entry_dir = os.path.dirname(entry_name)
                classification_hint = entry_dir if entry_dir and entry_dir not in ("", ".") else None

                child_jobs.append(
                    {
                        "id": uuid.uuid4().hex,
                        "tenant_id": tenant_id,
                        "object_key": entry_object_key,
                        "original_filename": basename,
                        "size_bytes": member.size,
                        "status": "pending",
                        "kind": "file",
                        "parent_job_id": archive_job_id,
                        "classification_hint": classification_hint,
                    }
                )
                stats.uploaded += 1
        finally:
            tf.close()

        return Ok(None)

    async def drain_pending_archives(
        self,
        limit: int = 5,
    ) -> Result[int, str]:
        """Fetch and process up to *limit* pending archive jobs."""
        fetch = await self._ingestion_job_repo.fetch_pending(
            limit=limit,
            kind="archive",
        )
        if fetch.is_err():
            logger.error(
                "[ArchiveExtract] fetch_pending(archive) failed: %s",
                fetch.unwrap_err(),
            )
            return Result.err("Failed to fetch pending archive jobs")

        jobs = fetch.unwrap()
        if not jobs:
            return Result.ok(0)

        processed = 0
        for job in jobs:
            result = await self(job["id"])
            if result.is_ok():
                processed += 1

        return Result.ok(processed)

    async def _fail_job(self, job_id: str, error_detail: str) -> None:
        try:
            await self._ingestion_job_repo.update_status(
                job_id,
                status="failed",
                error_detail=error_detail,
            )
        except Exception as exc:
            logger.error(
                "[ArchiveExtract] failed to mark job=%s as failed: %s",
                job_id,
                exc,
            )
