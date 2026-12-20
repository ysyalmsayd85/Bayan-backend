"""Phase 3 — Process pending ingestion jobs.

application/use_cases/process_ingestion_jobs_use_case.py
────────────────────────────────────────────────────────
Drains ``pending`` ingestion jobs: parses the filename, classifies the
book, checks for duplicates via ``generate_book_hash``, and creates or
rejects the book accordingly.
"""

from __future__ import annotations

import logging

from application.ports.external.file_storage_port import FileStoragePort
from application.ports.repositories.book_repo import BookRepo
from application.ports.repositories.ingestion_job_repo import IngestionJobRepo
from application.services.categorization_service import CategorizationService
from domain.entities.book import Book as BookEntity
from domain.services.book_hash import generate_book_hash
from domain.services.filename_parser import ParsedFilename, parse_filename
from shared.constants import DEFAULT_TENANT_ID
from shared.ids import BookId, TenantId
from shared.result import Err, Ok, Result
from shared.tenant_context import TenantContext
from shared.time_utils import utc_now

logger = logging.getLogger(__name__)


class ProcessIngestionJobsUseCase:
    """Process pending ingestion jobs sequentially.

    Each job goes through: parse → classify → dedup → publish | review.
    """

    def __init__(
        self,
        ingestion_job_repo: IngestionJobRepo,
        book_repo: BookRepo,
        categorization_service: CategorizationService,
        file_storage: FileStoragePort,
    ) -> None:
        self._ingestion_job_repo = ingestion_job_repo
        self._book_repo = book_repo
        self._categorization_service = categorization_service
        self._file_storage = file_storage

    async def drain_pending(self, limit: int = 10) -> Result[int, None]:
        """Fetch and process up to *limit* pending jobs.

        Returns the number of jobs processed (success or failure).
        This method never raises — individual job errors are captured
        in the job record's ``error_detail``.
        """
        claim = getattr(self._ingestion_job_repo, "claim_pending", None)
        if claim is not None:
            fetch_result = await claim(limit=limit)
            if fetch_result.is_err():
                logger.error("[ProcessIngestionJobs] claim_pending failed: %s", fetch_result.unwrap_err())
                return Result.err(None)
        else:
            fetch_result = await self._ingestion_job_repo.fetch_pending(limit=limit)
            if fetch_result.is_err():
                logger.error("[ProcessIngestionJobs] fetch_pending failed: %s", fetch_result.unwrap_err())
                return Result.err(None)

        jobs = fetch_result.unwrap()
        if not jobs:
            return Result.ok(0)

        processed = 0
        for job in jobs:
            self._current_job = job
            try:
                await self._process_one(job)
            finally:
                self._current_job = None
            processed += 1

        return Result.ok(processed)

    async def _process_one(self, job: dict) -> None:
        job_id: str = job["id"]
        object_key: str = job["object_key"]
        filename: str = job["original_filename"]
        size_bytes: int = job["size_bytes"]

        try:
            # If claim_pending() was used, job is already marked processing atomically.
            if str(job.get("status")) != "processing":
                mark = await self._ingestion_job_repo.update_status(
                    job_id,
                    status="processing",
                    expected_status="pending",
                )
                if mark.is_err():
                    # Another worker claimed/changed it; skip safely.
                    return

            parsed = parse_filename(filename)
            if not parsed.title:
                await self._ingestion_job_repo.update_status(
                    job_id,
                    status="failed",
                    error_detail="Could not parse title from filename",
                )
                return

            classification_hint = job.get("classification_hint")
            corpus = f"{parsed.title} {parsed.author}".strip()
            outcome = await self._categorization_service.classify(
                corpus=corpus,
                fallback_category_id=10,
                hint=classification_hint,
            )

            book_hash = generate_book_hash(parsed.title, parsed.author)
            existing = await self._book_repo.find_by_hash(book_hash)

            if existing.is_err():
                await self._ingestion_job_repo.update_status(
                    job_id,
                    status="failed",
                    error_detail=f"Error checking for duplicates: {existing.unwrap_err().name}",
                    extracted_title=parsed.title,
                    extracted_author=parsed.author,
                    category_id=outcome.category_id,
                    classification_confidence=1.0 if outcome.confident else 0.0,
                )
                return

            existing_book = existing.unwrap()

            if existing_book is not None:
                await self._ingestion_job_repo.update_status(
                    job_id,
                    status="duplicate",
                    book_id=int(existing_book.id),
                    extracted_title=parsed.title,
                    extracted_author=parsed.author,
                    category_id=outcome.category_id,
                    classification_confidence=1.0 if outcome.confident else 0.0,
                )
                logger.info(
                    "[ProcessIngestionJobs] duplicate job=%s hash=%s book_id=%d",
                    job_id,
                    book_hash,
                    int(existing_book.id),
                )
                return

            await self._do_publish(
                job_id=job_id,
                object_key=object_key,
                size_bytes=size_bytes,
                parsed=parsed,
                category_id=outcome.category_id,
                confident=outcome.confident,
                book_hash=book_hash,
            )

        except Exception as exc:
            logger.error(
                "[ProcessIngestionJobs] unexpected error job=%s: %s",
                job_id,
                exc,
                exc_info=True,
            )
            try:
                await self._ingestion_job_repo.update_status(
                    job_id,
                    status="failed",
                    error_detail=f"Unexpected error: {exc}",
                )
            except Exception as update_err:
                logger.error(
                    "[ProcessIngestionJobs] failed to update job=%s after exception: %s",
                    job_id,
                    update_err,
                )

    async def _do_publish(
        self,
        job_id: str,
        object_key: str,
        size_bytes: int,
        parsed: ParsedFilename,
        category_id: int,
        confident: bool,
        book_hash: str,
    ) -> None:
        confidence = 1.0 if confident else 0.0
        file_url_result = await self._file_storage.get_public_url(object_key)
        if file_url_result.is_err():
            await self._ingestion_job_repo.update_status(
                job_id,
                status="failed",
                error_detail=f"Failed to get public URL: {file_url_result.unwrap_err().name}",
                extracted_title=parsed.title,
                extracted_author=parsed.author,
                category_id=category_id,
                classification_confidence=confidence,
            )
            return

        file_url = file_url_result.unwrap()

        tenant_id = (self._current_job or {}).get("tenant_id") if hasattr(self, "_current_job") else None
        # Prefer explicit job tenant (F-10). Fall back to default tenant, never ambient request context.
        resolved_tenant = str(tenant_id) if tenant_id else str(DEFAULT_TENANT_ID)
        book = BookEntity(
            tenant_id=TenantId(resolved_tenant),
            id=BookId(0),
            title=parsed.title,
            author=parsed.author,
            category_id=category_id,
            file_url=file_url,
            file_size_mb=round(size_bytes / 1_000_000, 6),
            book_hash=book_hash,
            added_at=utc_now(),
        )

        add_result = await self._book_repo.add(book)
        if add_result.is_err():
            err = add_result.unwrap_err()
            final_status = "duplicate" if err.name == "CONFLICT" else "failed"
            await self._ingestion_job_repo.update_status(
                job_id,
                status=final_status,
                extracted_title=parsed.title,
                extracted_author=parsed.author,
                category_id=category_id,
                classification_confidence=confidence,
                error_detail=f"Failed to add book: {err.name}",
            )
            return

        book_id = int(add_result.unwrap())
        final_status = "published" if confident else "needs_review"

        await self._ingestion_job_repo.update_status(
            job_id,
            status=final_status,
            book_id=book_id,
            extracted_title=parsed.title,
            extracted_author=parsed.author,
            category_id=category_id,
            classification_confidence=confidence,
        )
        logger.info(
            "[ProcessIngestionJobs] %s job=%s book_id=%d title=%s",
            final_status,
            job_id,
            book_id,
            parsed.title,
        )

    async def reprocess_from_review(
        self,
        job_id: str,
        *,
        title: str | None = None,
        author: str | None = None,
        category_id: int | None = None,
    ) -> Result[int, str]:
        """Admin approves/re-corrects a ``needs_review`` job and publishes it.

        Returns ``Ok(book_id)`` on success, ``Err(message)`` on failure.
        """
        fetch = await self._ingestion_job_repo.get_by_id(job_id)
        if fetch.is_err():
            return Err("Internal error fetching job")
        job = fetch.unwrap()
        if job is None:
            return Err("Job not found")
        if job["status"] not in ("needs_review", "published"):
            return Err(f"Cannot reprocess job in status '{job['status']}'")

        actual_title = title if title is not None else job["extracted_title"]
        actual_author = author if author is not None else job["extracted_author"]
        actual_category_id = category_id if category_id is not None else job["category_id"]

        if not actual_title:
            return Err("A title is required to publish")

        await self._ingestion_job_repo.update_metadata(
            job_id,
            title=actual_title,
            author=actual_author,
            category_id=actual_category_id,
        )

        book_hash = generate_book_hash(actual_title, actual_author or "")
        existing = await self._book_repo.find_by_hash(book_hash)
        if existing.is_err():
            return Err(f"Error checking for duplicates: {existing.unwrap_err().name}")
        existing_book = existing.unwrap()
        if existing_book is not None:
            await self._ingestion_job_repo.update_status(
                job_id,
                status="duplicate",
                book_id=int(existing_book.id),
                extracted_title=actual_title,
                extracted_author=actual_author,
                category_id=actual_category_id,
                classification_confidence=1.0,
            )
            return Err(f"Duplicate of existing book id={int(existing_book.id)}")

        object_key = job["object_key"]
        size_bytes = job["size_bytes"]
        parsed = ParsedFilename(title=actual_title, author=actual_author or "", extension="")
        await self._do_publish(
            job_id=job_id,
            object_key=object_key,
            size_bytes=size_bytes,
            parsed=parsed,
            category_id=actual_category_id,
            confident=True,
            book_hash=book_hash,
        )

        final = await self._ingestion_job_repo.get_by_id(job_id)
        if final.is_err():
            return Err("Job not found after publish")
        final_data = final.unwrap()
        if final_data is None:
            return Err("Job not found after publish")

        book_id = final_data["book_id"]
        return Ok(book_id) if book_id else Err("No book_id after publish")

    async def retry_job(self, job_id: str) -> Result[None, str]:
        """Re-queue a ``failed`` job as ``pending``."""
        fetch = await self._ingestion_job_repo.get_by_id(job_id)
        if fetch.is_err():
            return Err("Internal error fetching job")
        job = fetch.unwrap()
        if job is None:
            return Err("Job not found")
        if job["status"] != "failed":
            return Err(f"Cannot retry job in status '{job['status']}'")

        result = await self._ingestion_job_repo.update_status(
            job_id,
            status="pending",
            error_detail=None,
        )
        if result.is_err():
            return Err("Internal error updating job")
        return Ok(None)
