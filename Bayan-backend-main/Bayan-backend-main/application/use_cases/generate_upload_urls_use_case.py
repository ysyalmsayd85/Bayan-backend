"""Use Case: Generate presigned upload URLs for bulk book ingestion.

application/use_cases/generate_upload_urls_use_case.py
──────────────────────────────────────────────────────────────────────────────

Produces presigned PUT URLs so the admin frontend can upload book files
directly to Cloudflare R2 without routing bytes through the FastAPI server.
"""

from __future__ import annotations

import logging
import uuid
from dataclasses import dataclass

from application.ports.external.file_storage_port import FileStoragePort
from shared.errors import AppError
from shared.result import Ok, Result

logger = logging.getLogger(__name__)

# ── Allowed extensions (mirrors upload_book_use_case.py) ─────────────────────

_ALLOWED_EXTENSIONS: frozenset[str] = frozenset(
    {
        "pdf",
        "epub",
        "mobi",
        "djvu",
        "fb2",
        "zip",
        "tar",
        "tgz",
        "tar.gz",
    }
)

_ARCHIVE_EXTENSIONS: frozenset[str] = frozenset({"zip", "tar", "tgz", "tar.gz"})

_UNSUPPORTED_ARCHIVE_EXTENSIONS: frozenset[str] = frozenset({"rar", "7z"})

_MIME_MAP: dict[str, str] = {
    "pdf": "application/pdf",
    "epub": "application/epub+zip",
    "mobi": "application/x-mobipocket-ebook",
    "djvu": "image/vnd.djvu",
    "fb2": "application/x-fictionbook+xml",
    "zip": "application/zip",
    "tar": "application/x-tar",
    "tgz": "application/gzip",
    "tar.gz": "application/gzip",
}


# ── DTOs ─────────────────────────────────────────────────────────────────────


@dataclass(frozen=True, slots=True, kw_only=True)
class UploadUrlFileItem:
    filename: str
    size_bytes: int
    content_type: str


@dataclass(frozen=True, slots=True, kw_only=True)
class UploadUrlResultItem:
    filename: str
    object_key: str | None = None
    upload_url: str | None = None
    error: str | None = None


@dataclass(frozen=True, slots=True, kw_only=True)
class GenerateUploadUrlsInput:
    files: tuple[UploadUrlFileItem, ...]
    max_files: int = 500
    max_size_mb: int = 200
    max_archive_size_gb: int = 4


@dataclass(frozen=True, slots=True, kw_only=True)
class GenerateUploadUrlsOutput:
    items: tuple[UploadUrlResultItem, ...]


# ── Helpers ──────────────────────────────────────────────────────────────────


def _sanitize_filename(raw: str) -> str:
    safe = raw.strip().replace(" ", "_")
    safe = "".join(c for c in safe if c.isalnum() or c in "._-")
    return safe or "unnamed"


def _get_extension(filename: str) -> str:
    if "." not in filename:
        return ""
    lower = filename.lower().strip()
    if lower.endswith(".tar.gz"):
        return "tar.gz"
    return lower.rsplit(".", 1)[-1]


def _allowed_mime(ext: str) -> str | None:
    return _MIME_MAP.get(ext)


def _is_archive(ext: str) -> bool:
    return ext in _ARCHIVE_EXTENSIONS


# ── Use Case ─────────────────────────────────────────────────────────────────


class GenerateUploadUrlsUseCase:
    def __init__(self, file_storage: FileStoragePort) -> None:
        self._file_storage = file_storage

    async def __call__(self, input_dto: GenerateUploadUrlsInput) -> Result[GenerateUploadUrlsOutput, AppError]:
        items: list[UploadUrlResultItem] = []

        for file_item in input_dto.files:
            ext = _get_extension(file_item.filename)
            mime = _allowed_mime(ext)
            is_archive = _is_archive(ext)

            if ext in _UNSUPPORTED_ARCHIVE_EXTENSIONS:
                items.append(
                    UploadUrlResultItem(
                        filename=file_item.filename,
                        error=f"Unsupported archive format '{ext}'. Supported archive formats: "
                        f"{', '.join(sorted(_ARCHIVE_EXTENSIONS))}",
                    )
                )
                continue

            if not ext or ext not in _ALLOWED_EXTENSIONS:
                items.append(
                    UploadUrlResultItem(
                        filename=file_item.filename,
                        error=f"Unsupported extension '{ext}'. Allowed: {', '.join(sorted(_ALLOWED_EXTENSIONS))}",
                    )
                )
                continue

            if is_archive:
                max_size = input_dto.max_archive_size_gb * 1_073_741_824
                error_msg = f"Archive exceeds maximum size of {input_dto.max_archive_size_gb} GB."
            else:
                max_size = input_dto.max_size_mb * 1_048_576
                error_msg = f"File exceeds maximum size of {input_dto.max_size_mb} MB."

            if file_item.size_bytes > max_size:
                items.append(
                    UploadUrlResultItem(
                        filename=file_item.filename,
                        error=error_msg,
                    )
                )
                continue

            safe_name = _sanitize_filename(file_item.filename)
            prefix = "books/archives" if is_archive else "books/incoming"
            object_key = f"{prefix}/{uuid.uuid4().hex}/{safe_name}"

            result = await self._file_storage.generate_presigned_upload_url(
                object_key=object_key,
                content_type=mime or "application/octet-stream",
                max_size=file_item.size_bytes,
            )

            if result.is_err():
                err = result.unwrap_err()
                logger.error(
                    "[GenerateUploadUrls] failed to sign URL for %s: %s",
                    file_item.filename,
                    err,
                )
                items.append(
                    UploadUrlResultItem(
                        filename=file_item.filename,
                        error=f"Failed to generate upload URL: {err.name}",
                    )
                )
                continue

            items.append(
                UploadUrlResultItem(
                    filename=file_item.filename,
                    object_key=object_key,
                    upload_url=result.unwrap(),
                )
            )

        return Ok(GenerateUploadUrlsOutput(items=tuple(items)))
