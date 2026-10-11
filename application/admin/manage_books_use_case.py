"""ManageBooksUseCase — administrative management of the book catalogue.

application/admin/manage_books_use_case.py
──────────────────────────────────────────────────────────────────────────────

Responsibilities
────────────────
1. **Update book** — edit metadata (title, author, description, tags,
   category, publication year, cover) of an existing book.
2. **Delete book** — remove a book from the catalogue (soft-delete
   semantics chosen by the caller via ``soft=True``).
3. **Audit trail** — every successful mutation emits an ``AuditEvent`` via
   ``AuditRepo``.
4. **Search sync** — best-effort sync of the search index on update /
   delete (mirrors ``UploadBookUseCase``); DB is authoritative on failure.

Architecture Guard — zero imports from ``infrastructure.*``.  All state
flows through constructor-injected Port interfaces.

Monadic flow — every public method returns ``Result[T, AppError]``.

B-10 (Phase 6): Adds the previously-missing admin book edit/delete API.
"""

from __future__ import annotations

import logging
import uuid
from dataclasses import dataclass, field
from datetime import UTC, datetime
from typing import Any

from application.ports.external.search_port import SearchPort
from application.ports.repositories.audit_repo import AuditRepo
from application.ports.repositories.book_repo import BookRepo
from domain.entities.audit_event import AuditEvent
from domain.entities.book import Book
from shared.constants import DEFAULT_TENANT_ID
from shared.errors import AppError
from shared.ids import BookId, UserId
from shared.result import Err, Ok, Result
from shared.tenant_context import TenantContext

logger = logging.getLogger("bayan.admin.manage_books")

__all__ = [
    "ManageBooksUseCase",
    "UpdateBookResult",
]


@dataclass(frozen=True)
class UpdateBookResult:
    """Carries the mutated book and the audit-trail ID."""

    book: Book
    changes: dict[str, dict[str, Any]] = field(default_factory=dict)


class ManageBooksUseCase:
    """Coordinate administrative book catalogue operations for an admin actor."""

    _SENTINEL: Any = object()

    def __init__(
        self,
        book_repo: BookRepo,
        audit_repo: AuditRepo,
        search_port: SearchPort | None = None,
    ) -> None:
        """Inject repository dependencies for book management."""
        self._books = book_repo
        self._audit = audit_repo
        self._search = search_port

    # ═══════════════════════════════════════════════════════════════════════
    # Private helpers
    # ═══════════════════════════════════════════════════════════════════════

    async def _write_audit(
        self,
        audit_id: str,
        actor_id: UserId,
        action: str,
        metadata: dict[str, Any],
    ) -> Result[None, AppError]:
        """Construct and persist an AuditEvent with keyword arguments."""
        event = AuditEvent(
            tenant_id=TenantContext.get() or DEFAULT_TENANT_ID,
            id=audit_id,
            timestamp=datetime.now(tz=UTC),
            actor_id=actor_id,
            action=action,
            metadata=metadata,
        )
        return await self._audit.log_event(event)

    async def _load_book(self, book_id: int) -> Result[Book, AppError]:
        """Load a book by ID, surfacing NOT_FOUND when absent."""
        result = await self._books.get_by_id(BookId(book_id))
        if isinstance(result, Err):
            return result
        book = result.unwrap()
        if book is None:
            return Err(AppError.NOT_FOUND)
        return Ok(book)

    def _rebuild_with(
        self,
        book: Book,
        *,
        title: str,
        author: str,
        description: str,
        tags: str,
        pub_year: int | None,
        category_id: int | None,
        cover_url: str | None,
    ) -> Book:
        """Reconstruct the frozen Book with resolved field values."""
        return Book(
            tenant_id=book.tenant_id,
            id=book.id,
            title=title,
            author=author,
            author_id=book.author_id,
            description=description,
            tags=tags,
            pub_year=pub_year,
            category_id=category_id,
            file_url=book.file_url,
            cover_url=cover_url,
            file_id=book.file_id,
            file_unique_id=book.file_unique_id,
            file_size_mb=book.file_size_mb,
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

    async def _sync_search_index(
        self,
        book: Book,
    ) -> None:
        """Best-effort search-index sync; non-fatal on failure."""
        if self._search is None:
            return
        try:
            await self._search.index_book(
                int(book.id),
                book.title,
                book.author,
                book.tags,
            )
        except Exception:
            logger.exception("[manage_books] search index update failed book_id=%s", book.id)

    async def _remove_search_index(self, book_id: int) -> None:
        """Best-effort search-index removal; non-fatal on failure."""
        if self._search is None:
            return
        try:
            await self._search.remove_book(book_id)
        except Exception:
            logger.exception("[manage_books] search index removal failed book_id=%s", book_id)

    # ═══════════════════════════════════════════════════════════════════════
    # Public interface
    # ═══════════════════════════════════════════════════════════════════════

    async def update_book(
        self,
        actor_id: UserId,
        book_id: int,
        *,
        title: str | None = None,
        author: str | None = None,
        description: str | None = None,
        tags: str | None = None,
        pub_year: int | None = _SENTINEL,
        category_id: int | None = _SENTINEL,
        cover_url: str | None = _SENTINEL,
    ) -> Result[UpdateBookResult, AppError]:
        """Update an existing book's metadata.

        Parameters mirror the editable metadata fields.  The two sentinels
        (``pub_year``, ``category_id``, ``cover_url``) distinguish "leave
        unchanged" (default) from an explicit ``None``.  For ``title`` /
        ``author`` / ``description`` / ``tags`` a value of ``None`` means
        "leave unchanged"; pass an empty string to clear a text field.

        Returns
        -------
        ``Ok(UpdateBookResult)``
        ``Err(AppError.NOT_FOUND)``       — book does not exist.
        ``Err(AppError.INVALID_INPUT)``   — empty/whitespace title or author,
                                            or no fields actually changed.
        ``Err(AppError.UNAVAILABLE)``     — transient repository failure.
        """
        load = await self._load_book(book_id)
        if isinstance(load, Err):
            return load
        book = load.unwrap()

        changes: dict[str, dict[str, Any]] = {}

        new_title = title if title is not None else book.title
        if title is not None and title.strip() != book.title:
            changes["title"] = {"before": book.title, "after": title.strip()}
        new_title = new_title.strip()
        if not new_title:
            return Err(AppError.INVALID_INPUT)

        new_author = author if author is not None else book.author
        if author is not None and author.strip() != book.author:
            changes["author"] = {"before": book.author, "after": author.strip()}
        new_author = new_author.strip()
        if not new_author:
            return Err(AppError.INVALID_INPUT)

        if description is not None and description != book.description:
            changes["description"] = {"before": book.description, "after": description}
        new_description = description if description is not None else book.description

        if tags is not None and tags != book.tags:
            changes["tags"] = {"before": book.tags, "after": tags}
        new_tags = tags if tags is not None else book.tags

        if pub_year is not self._SENTINEL and pub_year != book.pub_year:
            changes["pub_year"] = {"before": book.pub_year, "after": pub_year}
        new_pub_year = book.pub_year if pub_year is self._SENTINEL else pub_year

        if category_id is not self._SENTINEL and category_id != book.category_id:
            changes["category_id"] = {"before": book.category_id, "after": category_id}
        new_category_id = book.category_id if category_id is self._SENTINEL else category_id

        if cover_url is not self._SENTINEL and cover_url != book.cover_url:
            changes["cover_url"] = {"before": book.cover_url, "after": cover_url}
        new_cover_url = book.cover_url if cover_url is self._SENTINEL else cover_url

        if not changes:
            return Err(AppError.INVALID_INPUT)

        updated = self._rebuild_with(
            book,
            title=new_title,
            author=new_author,
            description=new_description,
            tags=new_tags,
            pub_year=new_pub_year,
            category_id=new_category_id,
            cover_url=new_cover_url,
        )

        save = await self._books.update(updated)
        if isinstance(save, Err):
            return save

        audit_id = str(uuid.uuid4())
        audit = await self._write_audit(
            audit_id=audit_id,
            actor_id=actor_id,
            action="BOOK_UPDATED",
            metadata={"book_id": book_id, "changes": changes},
        )
        if isinstance(audit, Err):
            return audit

        await self._sync_search_index(updated)

        return Ok(UpdateBookResult(book=updated, changes=changes))

    async def delete_book(
        self,
        actor_id: UserId,
        book_id: int,
    ) -> Result[int, AppError]:
        """Permanently delete a book from the catalogue.

        Returns the deleted ``book_id``.

        ``Err(AppError.NOT_FOUND)`` — book does not exist (or already gone).
        """
        load = await self._load_book(book_id)
        if isinstance(load, Err):
            return load

        del_result = await self._books.delete(book_id)
        if isinstance(del_result, Err):
            return del_result

        audit_id = str(uuid.uuid4())
        audit = await self._write_audit(
            audit_id=audit_id,
            actor_id=actor_id,
            action="BOOK_DELETED",
            metadata={"book_id": book_id, "title": load.unwrap().title},
        )
        if isinstance(audit, Err):
            return audit

        await self._remove_search_index(book_id)

        return Ok(book_id)
