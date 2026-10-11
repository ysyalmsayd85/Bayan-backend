"""AuthorRepo — outbound repository port for the Author aggregate.

application/ports/repositories/author_repo.py
─────────────────────────────────────────────────────────────────────

F3 introduces a dedicated ``Author`` entity backed by the ``authors``
table.  This port exposes the persistence operations the application
layer needs to look authors up, create them on demand, and browse the
catalogue by author.

Book authorship links live on the ``Book`` aggregate (``books.author_id``);
the adapter that writes books is responsible for keeping that link in sync
with the ``authors`` table via :meth:`get_or_create`.
"""

from __future__ import annotations

from typing import Protocol, runtime_checkable

from domain.entities.author import Author
from shared.errors import AppError
from shared.ids import AuthorId, TenantId
from shared.pagination import Page, Paginated
from shared.result import Result

__all__ = ["AuthorRepo", "AuthorWithCount"]


@runtime_checkable
class AuthorRepo(Protocol):
    """Outbound port: persistence operations for the ``Author`` aggregate.

    All methods are asynchronous.  ``@runtime_checkable`` mirrors the other
    repository ports so ``isinstance(adapter, AuthorRepo)`` works in DI
    wiring without importing a concrete type.
    """

    async def get_or_create(self, *, name: str, tenant_id: TenantId) -> Result[Author, AppError]:
        """Return the author row for *name* in *tenant_id*, creating it on first use.

        The name is trimmed before matching so ``" باولو كويلو "`` and
        ``"باولو كويلو"`` resolve to the same row.  Returns
        ``Err(AppError.INVALID_INPUT)`` for a blank name.
        """
        ...

    async def get_by_id(self, author_id: AuthorId) -> Result[Author, AppError]:
        """Fetch a single ``Author`` by its strong identity.

        ``Err(AppError.NOT_FOUND)`` when no author carries *author_id*.
        """
        ...

    async def list_with_counts(
        self,
        *,
        page: Page,
        search: str = "",
    ) -> Result[Paginated[AuthorWithCount], AppError]:
        """Return a page of authors with their book counts.

        Authors are ordered by descending book count, then name, so the
        most productive writers surface first.  ``search`` filters by
        case-insensitive substring on the author name.
        """
        ...

    async def count_books(self, author_id: AuthorId) -> Result[int, AppError]:
        """Return the number of books attributed to *author_id*.

        ``Ok(0)`` is valid for an author with no books.
        """
        ...


@runtime_checkable
class AuthorWithCount(Protocol):
    """A read-model pairing an ``Author`` with its live book count."""

    author: Author
    book_count: int
