"""presentation/api/routers/admin_books_router.py.

Admin endpoints for bulk book ingestion via presigned upload URLs.
"""

from __future__ import annotations

import logging
from typing import Any

from fastapi import APIRouter, Depends, Query

from application.admin.manage_books_use_case import ManageBooksUseCase
from application.ports.external.file_storage_port import FileStoragePort
from application.ports.repositories.ingestion_job_repo import IngestionJobRepo
from application.use_cases.create_ingestion_jobs_use_case import (
    CreateIngestionJobsInput,
    CreateIngestionJobsUseCase,
    IngestItem,
)
from application.use_cases.generate_upload_urls_use_case import (
    GenerateUploadUrlsInput,
    GenerateUploadUrlsUseCase,
    UploadUrlFileItem,
)
from application.use_cases.process_archive_job_use_case import (
    ProcessArchiveJobUseCase,
)
from application.use_cases.process_ingestion_jobs_use_case import (
    ProcessIngestionJobsUseCase,
)
from config.settings import get_settings
from presentation.api.admin_rate_limiter import check_admin_rate_limit
from presentation.api.auth import require_admin_permission
from presentation.api.auth_deps import get_current_user
from presentation.api.dependencies import get_container, http_error, resolve_dep
from presentation.api.schemas.admin import StatusMessageOut
from presentation.api.schemas.book import BookOut, BookUpdateIn, BookUpdateOut
from presentation.api.schemas.bulk_upload import (
    IngestItemsIn,
    IngestJobDetailOut,
    IngestJobOut,
    IngestJobsListOut,
    IngestJobsOut,
    UpdateIngestJobIn,
    UpdateIngestJobOut,
    UploadUrlResultItemOut,
    UploadUrlsIn,
    UploadUrlsOut,
)
from shared.asyncio_utils import safe_task
from shared.errors import AppError
from shared.ids import UserId

logger = logging.getLogger("bayan.api.admin_books")

router = APIRouter(
    prefix="/admin/books",
    tags=["admin-books"],
    dependencies=[
        Depends(check_admin_rate_limit),
    ],
)


def get_generate_upload_urls_uc(
    container: object = Depends(get_container),
) -> GenerateUploadUrlsUseCase:
    return resolve_dep(container, GenerateUploadUrlsUseCase, "GenerateUploadUrlsUseCase")


def get_create_ingestion_jobs_uc(
    container: object = Depends(get_container),
) -> CreateIngestionJobsUseCase:
    return resolve_dep(container, CreateIngestionJobsUseCase, "CreateIngestionJobsUseCase")


def get_process_ingestion_jobs_uc(
    container: object = Depends(get_container),
) -> ProcessIngestionJobsUseCase:
    return resolve_dep(container, ProcessIngestionJobsUseCase, "ProcessIngestionJobsUseCase")


def get_process_archive_job_uc(
    container: object = Depends(get_container),
) -> ProcessArchiveJobUseCase:
    return resolve_dep(container, ProcessArchiveJobUseCase, "ProcessArchiveJobUseCase")


def get_manage_books_uc(
    container: object = Depends(get_container),
) -> ManageBooksUseCase:
    return resolve_dep(container, ManageBooksUseCase, "ManageBooksUseCase")


@router.post(
    "/upload-urls",
    response_model=UploadUrlsOut,
    dependencies=[Depends(require_admin_permission("admin.books", "book.upload"))],
)
async def generate_upload_urls(
    body: UploadUrlsIn,
    uc: GenerateUploadUrlsUseCase = Depends(get_generate_upload_urls_uc),
) -> UploadUrlsOut:
    """Generate presigned PUT URLs for direct browser-to-R2 upload.

    Returns one result entry per input file — valid entries carry an
    ``upload_url``; invalid entries (bad extension, oversized, signing
    error) carry an ``error`` string instead.  The client should upload
    each file directly to its ``upload_url`` and then call the ingest
    endpoint to register it.
    """
    settings = get_settings()
    max_files = settings.BULK_UPLOAD_MAX_FILES
    max_size_mb = settings.BULK_UPLOAD_MAX_SIZE_MB
    max_archive_size_gb = settings.ARCHIVE_MAX_SIZE_GB

    if len(body.files) > max_files:
        raise http_error(
            AppError.INVALID_INPUT,
            detail=f"Maximum {max_files} files per request.",
        )

    input_dto = GenerateUploadUrlsInput(
        files=tuple(
            UploadUrlFileItem(
                filename=f.filename,
                size_bytes=f.size_bytes,
                content_type=f.content_type,
            )
            for f in body.files
        ),
        max_files=max_files,
        max_size_mb=max_size_mb,
        max_archive_size_gb=max_archive_size_gb,
    )

    result = await uc(input_dto)
    if result.is_err():
        raise http_error(result.unwrap_err())

    output = result.unwrap()
    items_out = [
        UploadUrlResultItemOut(
            filename=item.filename,
            object_key=item.object_key,
            upload_url=item.upload_url,
            error=item.error,
        )
        for item in output.items
    ]
    return UploadUrlsOut(items=items_out)


@router.post("/ingest", response_model=IngestJobsOut)
async def create_ingestion_jobs(
    body: IngestItemsIn,
    _admin: None = Depends(require_admin_permission("admin.books", "book.upload")),
    uc: CreateIngestionJobsUseCase = Depends(get_create_ingestion_jobs_uc),
    process_uc: ProcessIngestionJobsUseCase = Depends(get_process_ingestion_jobs_uc),
    archive_uc: ProcessArchiveJobUseCase = Depends(get_process_archive_job_uc),
) -> IngestJobsOut:
    """Create ingestion jobs from previously uploaded file objects.

    For each item the endpoint validates that the object exists in R2 via
    a HEAD request.  Objects that exist get status ``pending``; missing
    objects get status ``failed`` with an error detail.

    After creating jobs, background tasks drain pending file and archive
    jobs (parse, classify, dedup, publish / extract).
    """
    settings = get_settings()
    max_size_bytes = settings.BULK_UPLOAD_MAX_SIZE_MB * 1024 * 1024
    max_archive_size_bytes = settings.ARCHIVE_MAX_SIZE_GB * 1024 * 1024 * 1024

    input_dto = CreateIngestionJobsInput(
        items=tuple(IngestItem(object_key=item.object_key, filename=item.filename) for item in body.items),
        max_file_size_bytes=max_size_bytes,
        max_archive_size_bytes=max_archive_size_bytes,
    )

    result = await uc(input_dto)
    if result.is_err():
        raise http_error(result.unwrap_err())

    output = result.unwrap()
    jobs_out = [
        IngestJobOut(
            id=j.id,
            object_key=j.object_key,
            original_filename=j.original_filename,
            size_bytes=j.size_bytes,
            status=j.status,
            kind=j.kind,
            error_detail=j.error_detail,
        )
        for j in output.jobs
    ]

    safe_task(process_uc.drain_pending(limit=10), name="drain_pending")
    safe_task(archive_uc.drain_pending_archives(limit=5), name="drain_archives")

    return IngestJobsOut(jobs=jobs_out)


@router.get(
    "/ingest-jobs",
    response_model=IngestJobsListOut,
    dependencies=[Depends(require_admin_permission("admin.books", "book.upload"))],
)
async def list_ingestion_jobs(
    status: str | None = None,
    page: int = Query(default=1, ge=1),
    page_size: int = Query(default=20, ge=1, le=100),
    container: object = Depends(get_container),
) -> IngestJobsListOut:
    """List ingestion jobs with optional status filter and pagination."""
    repo = resolve_dep(container, IngestionJobRepo, "IngestionJobRepo")  # type: ignore[type-abstract]
    result = await repo.list_jobs(status=status, page=page, page_size=page_size)
    if result.is_err():
        raise http_error(result.unwrap_err())
    items, total = result.unwrap()

    for item in items:
        if item.get("kind") == "archive":
            child = await repo.get_child_counts(item["id"])
            if child.is_ok() and child.unwrap():
                item["child_counts"] = child.unwrap()

    return IngestJobsListOut(
        items=[IngestJobDetailOut(**j) for j in items],
        total=total,
        page=page,
        page_size=page_size,
    )


@router.put(
    "/ingest-jobs/{job_id}",
    response_model=UpdateIngestJobOut,
    dependencies=[Depends(require_admin_permission("admin.books", "book.edit"))],
)
async def update_ingestion_job(
    job_id: str,
    body: UpdateIngestJobIn,
    process_uc: ProcessIngestionJobsUseCase = Depends(get_process_ingestion_jobs_uc),
) -> UpdateIngestJobOut:
    """Update a job's metadata and, if it was ``needs_review``, publish it."""
    result = await process_uc.reprocess_from_review(
        job_id,
        title=body.title,
        author=body.author,
        category_id=body.category_id,
    )
    if result.is_err():
        if result.unwrap_err() == "Job not found":
            raise http_error(AppError.NOT_FOUND, detail="Job not found")
        return UpdateIngestJobOut(id=job_id, book_id=None, status="error", message=result.unwrap_err())

    book_id = result.unwrap()
    return UpdateIngestJobOut(
        id=job_id,
        book_id=book_id,
        status="published",
        message="Job published successfully",
    )


@router.post(
    "/ingest-jobs/{job_id}/retry",
    response_model=StatusMessageOut,
    dependencies=[Depends(require_admin_permission("admin.books", "book.upload"))],
)
async def retry_ingestion_job(
    job_id: str,
    process_uc: ProcessIngestionJobsUseCase = Depends(get_process_ingestion_jobs_uc),
) -> StatusMessageOut:
    """Re-queue a failed job for processing."""
    result = await process_uc.retry_job(job_id)
    if result.is_err():
        msg = result.unwrap_err()
        if msg == "Job not found":
            raise http_error(AppError.NOT_FOUND, detail="Job not found")
        raise http_error(AppError.INVALID_INPUT, detail=msg)
    return StatusMessageOut(status="ok", message="Job re-queued")


@router.delete(
    "/ingest-jobs/{job_id}",
    response_model=StatusMessageOut,
    dependencies=[Depends(require_admin_permission("admin.books", "book.delete"))],
)
async def delete_ingestion_job(
    job_id: str,
    container: object = Depends(get_container),
) -> StatusMessageOut:
    """Discard a job and delete the orphaned R2 object if no book references it."""
    repo = resolve_dep(container, IngestionJobRepo, "IngestionJobRepo")  # type: ignore[type-abstract]
    fetch = await repo.get_by_id(job_id)
    if fetch.is_err():
        raise http_error(fetch.unwrap_err())
    job = fetch.unwrap()
    if job is None:
        raise http_error(AppError.NOT_FOUND, detail="Job not found")

    if job["book_id"] is None:
        file_storage = resolve_dep(container, FileStoragePort, "FileStoragePort")  # type: ignore[type-abstract]
        del_result = await file_storage.delete_file(job["object_key"])
        if del_result.is_err():
            logger.warning(
                "[delete_ingestion_job] failed to delete object_key=%s: %s",
                job["object_key"],
                del_result.unwrap_err(),
            )

    del_result = await repo.delete(job_id)
    if del_result.is_err():
        raise http_error(del_result.unwrap_err())

    return StatusMessageOut(status="ok", message="Job deleted")


@router.put(
    "/{book_id}",
    response_model=BookUpdateOut,
    dependencies=[Depends(require_admin_permission("admin.books", "book.edit"))],
)
async def update_book_metadata(
    book_id: int,
    body: BookUpdateIn,
    current_user: UserId = Depends(get_current_user),
    manage_books_uc: ManageBooksUseCase = Depends(get_manage_books_uc),
) -> BookUpdateOut:
    """Update a book's metadata (B-10).

    Only the fields present in the request body are modified; absent fields
    are left unchanged.
    """
    # None means "present but clear to null" for the clearable fields;
    # absent means "leave unchanged".  Only pass through the fields the
    # client actually supplied so absent fields are preserved.
    present = body.model_fields_set
    args: dict[str, Any] = {}
    if "title" in present:
        args["title"] = body.title
    if "author" in present:
        args["author"] = body.author
    if "description" in present:
        args["description"] = body.description
    if "tags" in present and body.tags is not None:
        args["tags"] = " ".join(body.tags)
    if "pub_year" in present:
        args["pub_year"] = body.pub_year
    if "category_id" in present:
        args["category_id"] = body.category_id
    if "cover_url" in present:
        args["cover_url"] = body.cover_url

    result = await manage_books_uc.update_book(
        actor_id=current_user,
        book_id=book_id,
        **args,
    )
    if result.is_err():
        raise http_error(result.unwrap_err())

    output = result.unwrap()
    return BookUpdateOut(
        book=BookOut.from_entity(output.book),
        changes=output.changes,
    )


@router.delete(
    "/{book_id}",
    response_model=StatusMessageOut,
    dependencies=[Depends(require_admin_permission("admin.books", "book.delete"))],
)
async def delete_book(
    book_id: int,
    current_user: UserId = Depends(get_current_user),
    manage_books_uc: ManageBooksUseCase = Depends(get_manage_books_uc),
) -> StatusMessageOut:
    """Delete a book from the catalogue (B-10)."""
    result = await manage_books_uc.delete_book(
        actor_id=current_user,
        book_id=book_id,
    )
    if result.is_err():
        raise http_error(result.unwrap_err())
    return StatusMessageOut(status="ok", message=f"Book {book_id} deleted")
