from __future__ import annotations

import logging
import uuid
from dataclasses import dataclass

from application.ports.external.file_storage_port import FileStoragePort
from application.ports.repositories.ingestion_job_repo import IngestionJobRepo
from shared.constants import DEFAULT_TENANT_ID
from shared.errors import AppError
from shared.result import Ok, Result
from shared.tenant_context import TenantContext

logger = logging.getLogger(__name__)

_ARCHIVE_EXTENSIONS: frozenset[str] = frozenset({"zip", "tar", "tgz", "tar.gz"})


def _get_extension(filename: str) -> str:
    if "." not in filename:
        return ""
    lower = filename.lower().strip()
    if lower.endswith(".tar.gz"):
        return "tar.gz"
    return lower.rsplit(".", 1)[-1]


@dataclass(frozen=True, slots=True, kw_only=True)
class IngestItem:
    object_key: str
    filename: str


@dataclass(frozen=True, slots=True, kw_only=True)
class CreateIngestionJobsInput:
    items: tuple[IngestItem, ...]
    max_file_size_bytes: int = 0
    max_archive_size_bytes: int = 0


@dataclass(frozen=True, slots=True, kw_only=True)
class IngestionJobResult:
    id: str
    object_key: str
    original_filename: str
    size_bytes: int
    status: str
    kind: str = "file"
    error_detail: str | None = None


@dataclass(frozen=True, slots=True, kw_only=True)
class CreateIngestionJobsOutput:
    jobs: tuple[IngestionJobResult, ...]


class CreateIngestionJobsUseCase:
    def __init__(
        self,
        file_storage: FileStoragePort,
        ingestion_job_repo: IngestionJobRepo,
    ) -> None:
        self._file_storage = file_storage
        self._ingestion_job_repo = ingestion_job_repo

    async def __call__(self, input_dto: CreateIngestionJobsInput) -> Result[CreateIngestionJobsOutput, AppError]:
        jobs: list[dict] = []

        for item in input_dto.items:
            size_bytes = 0
            status = "pending"
            error_detail: str | None = None

            size_result = await self._file_storage.get_file_size(item.object_key)
            if size_result.is_err():
                err = size_result.unwrap_err()
                if err == AppError.NOT_FOUND:
                    status = "failed"
                    error_detail = f"Object not found in storage: {item.object_key}"
                else:
                    status = "failed"
                    error_detail = f"Storage error: {err.name}"
            else:
                size_bytes = size_result.unwrap()

            ext = _get_extension(item.filename)
            kind = "archive" if ext in _ARCHIVE_EXTENSIONS else "file"

            # F5: post-PUT size revalidation — compare actual content-length
            # against the per-kind limit.  Fail the item (not the batch) on
            # SIZE_MISMATCH so other valid items can still be ingested.
            if status == "pending" and size_bytes > 0:
                limit = (
                    input_dto.max_archive_size_bytes
                    if kind == "archive" and input_dto.max_archive_size_bytes > 0
                    else input_dto.max_file_size_bytes
                )
                if limit > 0 and size_bytes > limit:
                    status = "failed"
                    error_detail = f"SIZE_MISMATCH: actual {size_bytes} bytes exceeds limit of {limit} bytes"
                    logger.warning(
                        "[CreateIngestionJobsUseCase] size mismatch key=%s actual=%d limit=%d",
                        item.object_key,
                        size_bytes,
                        limit,
                    )

            jobs.append(
                {
                    "id": uuid.uuid4().hex,
                    "tenant_id": str(TenantContext.get() or DEFAULT_TENANT_ID),
                    "object_key": item.object_key,
                    "original_filename": item.filename,
                    "size_bytes": size_bytes,
                    "status": status,
                    "kind": kind,
                    "error_detail": error_detail,
                }
            )

        result = await self._ingestion_job_repo.save_batch(jobs)
        if result.is_err():
            return Result.err(result.unwrap_err())

        saved = result.unwrap()
        out = CreateIngestionJobsOutput(
            jobs=tuple(
                IngestionJobResult(
                    id=j["id"],
                    object_key=j["object_key"],
                    original_filename=j["original_filename"],
                    size_bytes=j["size_bytes"],
                    status=j["status"],
                    kind=j.get("kind", "file"),
                    error_detail=j.get("error_detail"),
                )
                for j in saved
            )
        )
        return Ok(out)
