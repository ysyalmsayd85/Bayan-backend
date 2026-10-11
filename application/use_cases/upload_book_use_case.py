"""Use Case: Publish Book File.

application/use_cases/upload_book_use_case.py
──────────────────────────────────────────────────────────────────────────────

BAYAN MIGRATION (Centralized Core — Step 3)
───────────────────────────────────────────
Responsibility
──────────────
Given a book already persisted to object storage (Cloudflare R2) — identified
by its universal HTTPS URL returned from ``FileStoragePort.save_file`` — patch
the ``Book`` aggregate with that ``file_url`` (plus byte-size) so every
presentation interface (Telegram, Web, Mobile) can download it identically.

What changed in the migration
─────────────────────────────
• ``TelegramPort`` dependency REMOVED.  This use case no longer talks to any
  presentation gateway — it touches only ``BookRepo`` and ``FileStoragePort``.
• No more synthetic ``tg_msg:`` / ``tg_unique:`` identifiers.  The canonical
  reference is now ``Book.file_url`` (the R2 URL).
• ``UploadBookInput`` drops the Telegram-specific ``admin_user_id`` and
  ``caption`` fields.
• ``UploadBookOutput`` drops ``telegram_msg_id`` and exposes ``file_url``.

Atomic update contract
──────────────────────
The R2 upload (done by the caller via ``save_file``) and the ``BookRepo``
patch are two separate operations.  The object already lives in R2 before this
use case runs; here we only persist the URL onto the aggregate.  If the DB
patch fails the object still exists in R2 and the URL is returned in the log
context so an admin can reconcile manually.

Compliance
──────────
• Depends only on Port interfaces — zero infrastructure references.
• Result unwrapping uses isinstance + .unwrap() / .unwrap_err() exclusively.
"""

from __future__ import annotations

import logging
from dataclasses import dataclass

from application.ports.external.file_storage_port import FileStoragePort
from application.ports.external.quota_port import QuotaPort
from application.ports.external.search_port import SearchPort
from application.ports.repositories.book_repo import BookRepo
from application.ports.repositories.tenant_repo import TenantRepo
from application.use_cases.decorators import enforce_quota
from domain.entities.book import Book
from shared.constants import DEFAULT_TENANT_ID
from shared.errors import AppError
from shared.ids import BookId
from shared.result import Err, Ok, Result
from shared.tenant_context import TenantContext

logger = logging.getLogger(__name__)


# ══════════════════════════════════════════════════════════════════════════════
# File-extension / MIME helpers
# ══════════════════════════════════════════════════════════════════════════════

_ALLOWED_EXTENSIONS: frozenset[str] = frozenset({"pdf", "epub", "mobi", "djvu", "fb2"})

_MIME_MAP: dict[str, str] = {
    "pdf": "application/pdf",
    "epub": "application/epub+zip",
    "mobi": "application/x-mobipocket-ebook",
    "djvu": "image/vnd.djvu",
    "fb2": "application/x-fictionbook+xml",
}


def _sanitize_ext(raw: str) -> str:
    """Return a normalised, allow-listed extension string.

    Strips leading dots and lowercases; falls back to "pdf" for unknown
    or empty values so we never record an empty format hint.
    """
    clean = raw.lstrip(".").lower()
    return clean if clean in _ALLOWED_EXTENSIONS else "pdf"


def _ext_to_mime(ext: str) -> str:
    """Return the MIME type for *ext*, defaulting to application/octet-stream."""
    return _MIME_MAP.get(ext, "application/octet-stream")


# ══════════════════════════════════════════════════════════════════════════════
# Input / Output DTOs
# ══════════════════════════════════════════════════════════════════════════════


@dataclass(frozen=True, slots=True, kw_only=True)
class UploadBookInput:
    """Parameters required to publish a stored file onto a Book aggregate.

    book_id   — domain identity of the book being published.
    file_uri  — universal storage handle (R2 HTTPS URL) returned by
                FileStoragePort.save_file.  This is the value persisted into
                Book.file_url.
    file_ext  — format hint (e.g. "pdf", "epub") used for the MIME record.
    """

    book_id: BookId
    file_uri: str
    file_ext: str


@dataclass(frozen=True, slots=True, kw_only=True)
class UploadBookOutput:
    """Returned on a successful publish.

    book      — the updated Book entity (with file_url populated).
    file_url  — the universal storage URL persisted on the book.
    mime_type — MIME type inferred from file_ext (for audit/logging).
    """

    book: Book
    file_url: str
    mime_type: str


# ══════════════════════════════════════════════════════════════════════════════
# Use Case
# ══════════════════════════════════════════════════════════════════════════════


@enforce_quota("books_stored", "max_books")
class UploadBookUseCase:
    """Orchestrates: FileStoragePort (size) → BookRepo (patch file_url).

    Compliance
    ──────────
    • Depends only on Port interfaces — zero infrastructure references.
    • Zero presentation (Telegram) dependencies.
    • Result unwrapping uses isinstance + .unwrap() / .unwrap_err() exclusively.

    SaaS S4: quota enforcement via ``@enforce_quota``.

    Dependencies (injected, never imported directly):
    ──────────────────────────────────────────────────
    book_repo    — BookRepo port for fetching + updating the Book aggregate.
    file_storage — FileStoragePort port for resolving the stored object's size.
    quota_port   — QuotaPort for tier-based limit enforcement.
    tenant_repo  — TenantRepo for resolving the current tenant's tier.
    """

    def __init__(
        self,
        book_repo: BookRepo,
        file_storage: FileStoragePort,
        quota_port: QuotaPort,
        tenant_repo: TenantRepo,
        search_port: SearchPort | None = None,
    ) -> None:
        """Inject the ports this use case depends on."""
        self._book_repo = book_repo
        self._file_storage = file_storage
        self._quota_port = quota_port
        self._tenant_repo = tenant_repo
        self._search_port = search_port

    # ── Primary entry point ───────────────────────────────────────────────────

    async def __call__(self, input_dto: UploadBookInput) -> Result[UploadBookOutput, AppError]:
        """Publish a stored file's URL onto the Book aggregate.

        Flow
        ────
        1. Validate input (non-empty URI; allow-listed extension).
        2. Fetch the Book entity from BookRepo.
        3. Resolve file byte-size from FileStoragePort (metadata-only query).
        4. Patch the Book aggregate with file_url + size.
        5. Persist the patched entity via BookRepo.update.
        6. Return Ok(UploadBookOutput).

        Failure semantics
        ─────────────────
        Any step may return Err(AppError).  The error is propagated as-is to
        the caller (HarvestBookUseCase) which owns retry / reporting logic.
        We do NOT silently swallow failures here.
        """
        # ── Step 1: Validate input ────────────────────────────────────────────
        if not input_dto.file_uri:
            logger.error(
                "[PublishBook] rejected — empty file_uri for book_id=%s",
                input_dto.book_id,
            )
            return Err(AppError.INVALID_INPUT)

        safe_ext = _sanitize_ext(input_dto.file_ext)
        mime_type = _ext_to_mime(safe_ext)

        logger.debug(
            "[PublishBook] file_ext=%r → safe_ext=%r mime_type=%s",
            input_dto.file_ext,
            safe_ext,
            mime_type,
        )

        # ── Step 2: Fetch Book entity ─────────────────────────────────────────
        book_result = await self._book_repo.get_by_id(input_dto.book_id)

        if isinstance(book_result, Err):
            err = book_result.unwrap_err()
            logger.error(
                "[PublishBook] book not found in repo — book_id=%s: %s",
                input_dto.book_id,
                err,
            )
            return Err(err)

        book: Book = book_result.unwrap()

        # ── Step 3: Resolve file size (metadata-only query, no download) ──────
        file_size_mb: float = book.file_size_mb
        size_result = await self._file_storage.get_file_size(input_dto.file_uri)

        if isinstance(size_result, Ok):
            raw_bytes: int = size_result.unwrap()
            # Consistent MB (10^6) conversion, matching the canonical
            # bytes↔MB mapping in SqlalchemyBookRepo (LB4/fixed file_size).
            file_size_mb = round(raw_bytes / 1_000_000, 3)
        else:
            # Non-fatal — keep the existing size; log the anomaly.
            logger.warning(
                "[PublishBook] could not resolve file size for uri=%s: %s",
                input_dto.file_uri,
                size_result.unwrap_err(),
            )

        logger.info(
            "[PublishBook] publishing book_id=%s (%s) ext=%s size_mb=%.3f url=%s",
            input_dto.book_id,
            book.title[:60],
            safe_ext,
            file_size_mb,
            input_dto.file_uri,
        )

        # ── Step 4: Patch Book aggregate (immutable update) ───────────────────
        # Book is frozen=True; reconstruct with the universal file_url populated.
        # Legacy Telegram fields are preserved as-is (typically None for a
        # freshly harvested book).
        tenant_id = TenantContext.get() or DEFAULT_TENANT_ID
        patched_book = Book(
            tenant_id=tenant_id,
            id=book.id,
            title=book.title,
            author=book.author,
            description=book.description,
            tags=book.tags,
            pub_year=book.pub_year,
            category_id=book.category_id,
            file_url=input_dto.file_uri,
            cover_url=book.cover_url,
            file_id=book.file_id,
            file_unique_id=book.file_unique_id,
            file_size_mb=file_size_mb,
            book_hash=book.book_hash,
            work_key=book.work_key,
            source_url=book.source_url,
            license_type=book.license_type,
            license_url=book.license_url,
            provenance_source=book.provenance_source,
            access_type=book.access_type,
            submitted_by=book.submitted_by,
            views=book.views,
            downloads=book.downloads,
            added_at=book.added_at,
        )

        # ── Step 5: Persist the patched entity ───────────────────────────────
        update_result = await self._book_repo.update(patched_book)

        if isinstance(update_result, Err):
            err = update_result.unwrap_err()
            logger.error(
                "[PublishBook] BookRepo.update failed after successful R2 upload — "
                "book_id=%s url=%s mime=%s error=%s — manual reconciliation required.",
                input_dto.book_id,
                input_dto.file_uri,
                mime_type,
                err,
            )
            return Err(AppError.INTERNAL)

        logger.info(
            "[PublishBook] Book aggregate updated — book_id=%s url=%s size_mb=%.3f mime=%s",
            patched_book.id,
            input_dto.file_uri,
            file_size_mb,
            mime_type,
        )

        # ── Step 6: Best-effort search-index sync (F2) ───────────────────────
        # Keep the Elasticsearch index in line with the publish in the
        # authoritative repo.  Indexing failures are NON-fatal: a book whose
        # index row lags remains reachable via the Postgres FTS fallback and
        # the next publish re-syncs it.  The engine is only ever touched
        # after the DB commit above, so a crash between the two steps cannot
        # produce a "published but unpersisted" state.
        if self._search_port is not None:
            try:
                await self._search_port.index_book(
                    book_id=int(patched_book.id),
                    title=patched_book.title,
                    author=patched_book.author,
                    tags=patched_book.tags or "",
                )
                logger.info("[PublishBook] search index synced — book_id=%s", patched_book.id)
            except Exception as exc:
                logger.warning(
                    "[PublishBook] search index sync failed for book_id=%s — ignoring (DB is authoritative): %s",
                    patched_book.id,
                    exc,
                )

        return Ok(
            UploadBookOutput(
                book=patched_book,
                file_url=input_dto.file_uri,
                mime_type=mime_type,
            )
        )
