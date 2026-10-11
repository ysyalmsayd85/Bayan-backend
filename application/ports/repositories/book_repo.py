"""BookRepo — outbound repository port for the Book aggregate.

application/ports/repositories/book_repo.py
──────────────────────────────────────────────────────────────────────────────

... (جميع التعليقات الأصلية كما هي، لم تتغير)

BAYAN MIGRATION (Centralized Core — Step 2)
───────────────────────────────────────────
No method signatures change.  The contract is clarified:

* ``add`` and ``update`` now also persist ``Book.file_url`` — the universal
  Cloudflare R2 URL that supersedes Telegram's ``file_id`` as the canonical
  download reference.
* ``get_by_id`` / ``search`` return ``file_url`` hydrated on the ``Book``.
* The ``search`` "downloadable" predicate is satisfied by EITHER
  ``file_url`` OR the legacy ``file_id`` for the duration of the transition.
"""

from __future__ import annotations

from datetime import datetime
from typing import Protocol, runtime_checkable

from application.dto.search_dto import SearchQueryDTO
from domain.entities.book import Book
from shared.errors import AppError
from shared.ids import BookId
from shared.pagination import Page, Paginated
from shared.result import Result

__all__ = ["BookRepo"]


@runtime_checkable
class BookRepo(Protocol):
    """Outbound port: persistence operations for the ``Book`` aggregate root.

    All methods are asynchronous to support non-blocking I/O in database
    adapters (e.g. asyncpg).

    ``@runtime_checkable`` permits ``isinstance(adapter, BookRepo)`` checks
    in dependency-injection wiring and integration tests without importing
    any concrete type.
    """

    # ── queries ───────────────────────────────────────────────────────────

    async def get_trending_books(
        self,
        limit: int = 10,
        *,
        days: int = 30,
    ) -> Result[list[Book], AppError]:
        """Return the top *limit* books by views within the last *days*.

        This drives the "trending" section of the discover feed.
        """
        ...

    async def get_new_arrivals(
        self,
        limit: int = 10,
    ) -> Result[list[Book], AppError]:
        """Return the most recently added *limit* books.

        This drives the "new arrivals" section of the discover feed.
        """
        ...

    async def get_category_counts(self) -> Result[dict[int, int], AppError]:
        """Return a mapping of ``category_id → book_count`` for every
        category that has at least one downloadable book.

        This drives the "genres" section of the discover feed.
        """
        ...

    async def get_top_authors(
        self,
        limit: int = 10,
    ) -> Result[list[tuple[str, int]], AppError]:
        """Return the most-published authors with their book counts.

        Each tuple is ``(author_name, count)`` sorted descending by count.

        This drives the "authors" section of the discover feed.
        """
        ...

    async def get_by_id(self, book_id: BookId) -> Result[Book, AppError]:
        """Fetch a single ``Book`` by its strong identity.

        Parameters
        ----------
        ──────────
        book_id
            The canonical domain identifier for the requested book.

        Returns
        -------
        ───────
        ``Ok(Book)``
            The fully-hydrated aggregate as stored, including ``file_url``.

        ``Err(AppError)``
            - ``AppError.NOT_FOUND``   — no book with this ID exists.
            - ``AppError.UNAVAILABLE`` — transient storage failure; caller
              may retry.
            - ``AppError.INTERNAL``    — unexpected, non-retryable failure.

        Notes
        -----
        ─────
        Adapters MUST NOT return a partially-hydrated entity.  If lazy
        loading is involved, it must be resolved before returning.

        """
        ...

    async def get_books_by_category(
        self,
        category_id: int,
        limit: int = 500,
        offset: int = 0,
    ) -> Result[list[Book], AppError]:
        """Return books belonging to *category_id*, bounded by *limit*/*offset*.

        The query is deliberately capped (default 500) so category listing
        cannot materialise an unbounded result set (deep-audit §10.2).
        Callers that only need a few rows should pass a smaller *limit*.

        Parameters
        ----------
        ──────────
        category_id
            The numeric category identifier (1-48).
        limit
            Maximum number of rows to return (1–500).  Defaults to 500.
        offset
            Zero-based starting position in the full result-set.

        Returns
        -------
        ───────
        ``Ok(list[Book])``
            An (possibly empty) list of books.  An empty list is a valid
            ``Ok`` — it means the category exists but has no books yet.

        ``Err(AppError)``
            - ``AppError.UNAVAILABLE`` — transient storage failure.
            - ``AppError.INTERNAL``    — unexpected, non-retryable failure.

        """
        ...

    async def get_books_by_author(
        self,
        author_id: int,
        page: Page,
    ) -> Result[Paginated[Book], AppError]:
        """Return a page of books attributed to *author_id* (F3).

        Books are ordered by ``views DESC, id DESC`` so the author's most
        popular work surfaces first.  ``Paginated.total`` holds the full
        count of books by this author.

        Parameters
        ----------
        author_id
            The ``authors.id`` referenced by ``books.author_id``.
        page
            The requested slice of the result-set.

        Returns
        -------
        ``Ok(Paginated[Book])``
            A page of books.  An empty ``items`` list is a valid ``Ok`` —
            it means the author exists but has no books (yet).

        ``Err(AppError)``
            - ``AppError.UNAVAILABLE`` — transient storage failure.
            - ``AppError.INTERNAL``    — unexpected, non-retryable failure.

        """
        ...

    async def search(
        self,
        query: SearchQueryDTO,
    ) -> Result[Paginated[Book], AppError]:
        """Execute a paginated, optionally-filtered book search.

        Parameters
        ----------
        ──────────
        query
            Application-layer DTO carrying the raw query string, intent
            classification, pagination parameters, and optional category
            filter.  Adapters translate these into their native query DSL
            (SQL ``ILIKE``, FTS, Elasticsearch, …).

        Returns
        -------
        ───────
        ``Ok(Paginated[Book])``
            A page of matching books with total-count metadata.  An empty
            result set (``items=[]``) is a valid ``Ok`` response — it means
            the search succeeded but nothing matched, which is different
            from a failure.

        ``Err(AppError)``
            - ``AppError.INVALID_INPUT`` — the query cannot be translated
              (e.g. malformed ISBN filter).
            - ``AppError.UNAVAILABLE``   — search backend is unreachable.
            - ``AppError.INTERNAL``      — unexpected failure.

        Notes
        -----
        ─────
        Adapters MUST respect ``query.pagination.offset`` and
        ``query.pagination.limit`` for result slicing and MUST populate
        ``Paginated.total`` with the unsliced match count so callers can
        compute page counts.

        BAYAN MIGRATION: adapters SHOULD treat a book as downloadable when it
        carries EITHER a universal ``file_url`` OR a legacy Telegram
        ``file_id`` while rows are being backfilled.

        """
        ...

    async def get_count(self) -> Result[int, AppError]:
        """Return the total number of books in the library.

        Drives the "total books" tile on Phase 7's
        ``get_system_stats_use_case`` admin dashboard.

        Returns
        -------
        ───────
        ``Ok(int)``
            Non-negative count of all stored books.  ``Ok(0)`` is a valid
            response on a freshly initialised library.

        ``Err(AppError)``
            - ``AppError.UNAVAILABLE`` — transient storage failure.
            - ``AppError.INTERNAL``    — unexpected, non-retryable failure.

        Notes
        -----
        ─────
        Adapters MUST issue a single ``SELECT COUNT(*) FROM books`` (or
        backend-equivalent) call.  Loading entities and counting in Python
        is a contract violation — this method exists precisely to avoid
        that.

        """
        ...

    async def get_count_added_since(
        self,
        since: datetime,
    ) -> Result[int, AppError]:
        """Return the number of books added since *since* (UTC).

        Parameters
        ----------
        since:
            The cutoff datetime (UTC).  Books whose ``added_at`` is
            greater than or equal to this value are counted.

        Returns
        -------
        ``Ok(int)``
            Non-negative count of books added since *since*.
        ``Err(AppError)``
            - ``AppError.UNAVAILABLE`` — transient storage failure.
        """
        ...

    async def get_by_ids(
        self,
        book_ids: list[BookId],
    ) -> Result[dict[str, Book], AppError]:
        """Batch-fetch multiple books by their IDs.

        Returns a dict mapping ``str(book_id) → Book`` for every book that
        was found.  Books that do not exist are silently omitted — the caller
        decides how to handle missing entries (e.g. filter them out).

        This enables use cases such as the library feature where a list of
        ``book_id`` references must be enriched with full book entities in a
        single round-trip (no N+1).

        Parameters
        ----------
        ──────────
        book_ids
            A list of book identifiers to load.  Duplicates in the input list
            are harmless — the adapter MAY deduplicate internally.

        Returns
        -------
        ───────
        ``Ok(dict[str, Book])``
            A mapping of ``str(book_id) → Book`` for every book that was
            found.  The dict will be empty if none of the requested IDs
            exist.

        ``Err(AppError)``
            - ``AppError.UNAVAILABLE`` — transient storage failure.
            - ``AppError.INTERNAL``    — unexpected, non-retryable failure.
        """
        ...

    async def get_discover_seasonal(
        self,
    ) -> Result[list[dict], AppError]:
        """Return all active ``discover_seasonal`` rows ordered by
        ``sort_order``.

        Each dict has keys: ``id``, ``title``, ``description``, ``year``,
        ``month``, ``book_ids``, ``sort_order``.

        This drives the "seasonal" section of the discover feed.
        """
        ...

    # ── commands ──────────────────────────────────────────────────────────

    async def find_by_hash(self, book_hash: str) -> Result[Book | None, AppError]:
        """Look up a book by its stable SHA-256 hash.

        Returns ``Ok(Book)`` when found, ``Ok(None)`` when no book
        carries this hash, or ``Err`` on infrastructure failure.

        This is the primary deduplication primitive for the ingestion
        pipeline.
        """
        ...

    async def add(self, book: Book) -> Result[BookId, AppError]:
        """Persist a new ``Book`` aggregate for the first time.

        PHASE 1 FIX
        ───────────
        Return type changed from ``Result[None, AppError]`` to
        ``Result[BookId, AppError]`` to surface the DB-allocated identity
        of the newly persisted book.

        Parameters
        ----------
        ──────────
        book
            A fully-constructed domain entity.  The adapter stores all
            fields including ``file_url`` and domain events if the
            underlying store supports outbox.

        Returns
        -------
        ───────
        ``Ok(BookId)``
            The DB-allocated identity of the newly persisted book.

        ``Err(AppError)``
            - ``AppError.CONFLICT``     — a book with this hash already exists
              (unique constraint violation on ``book_hash``).
            - ``AppError.INVALID_INPUT``— a required field is missing or
              violates a storage constraint not caught by the domain.
            - ``AppError.UNAVAILABLE``  — transient I/O failure; caller may
              retry with back-off.
            - ``AppError.INTERNAL``     — unexpected, non-retryable failure.

        Notes
        -----
        ─────
        Adapters MUST return the generated ID (e.g., from ``RETURNING id``
        in PostgreSQL) and MUST NOT return ``Ok(None)`` even if the
        underlying store uses auto-increment.

        """
        ...

    async def update(self, book: Book) -> Result[None, AppError]:
        """Persist mutations to an existing ``Book`` aggregate.

        The entire aggregate is written; the adapter determines whether to
        use a full-replace strategy or a diff-patch approach internally.

        Parameters
        ----------
        ──────────
        book
            The mutated aggregate.  Its ``book.id`` identifies the record to
            update.  The adapter SHOULD use optimistic locking (e.g. a
            ``version`` field) to prevent lost-update anomalies.

        Returns
        -------
        ───────
        ``Ok(None)``
            All mutations were successfully persisted.

        ``Err(AppError)``
            - ``AppError.NOT_FOUND``    — no existing record for this ID;
              caller should use ``add`` instead.
            - ``AppError.CONFLICT``     — optimistic-lock version mismatch;
              caller should reload and retry.
            - ``AppError.UNAVAILABLE``  — transient I/O failure.
            - ``AppError.INTERNAL``     — unexpected, non-retryable failure.

        Notes
        -----
        ─────
        Adapters MUST NOT silently create a record when the book does not
        exist (no upsert semantics).  ``NOT_FOUND`` must be surfaced so the
        use-case can decide how to handle a missing precondition.

        BAYAN MIGRATION: this is the write path the harvester uses to attach
        the universal ``file_url`` to a book after a successful R2 upload;
        adapters MUST persist ``book.file_url``.

        """
        ...

    async def delete(self, book_id: int) -> Result[None, AppError]:
        """Permanently remove a ``Book`` from persistent storage.

        Used by the daily-discovery pipeline to roll back an orphaned
        phantom book when its queue enqueue ultimately fails and no retry
        remains (DD1), so the catalogue does not accumulate unreachable rows
        that consume a ``book_hash`` slot.

        Parameters
        ----------
        ──────────
        book_id
            The DB-allocated identity returned by :meth:`add`.

        Returns
        -------
        ───────
        ``Ok(None)``
            The row was removed (or was already absent).

        ``Err(AppError)``
            - ``AppError.NOT_FOUND``    — no record with this id existed.
            - ``AppError.UNAVAILABLE``  — transient I/O failure.
            - ``AppError.INTERNAL``     — unexpected, non-retryable failure.
        """
        ...

    async def increment_views(self, book_id: BookId) -> Result[None, AppError]:
        """Atomically increment the ``views`` counter for one book.

        Called best-effort (fire-and-forget) when a book's detail is served
        so that the "trending", "views" sort, and the rating heuristic reflect
        real read interest without paying the round-trip cost on the hot
        read path.

        Parameters
        ----------
        ──────────
        book_id
            The canonical domain identifier of the book whose ``views``
            counter should be incremented.

        Returns
        -------
        ───────
        ``Ok(None)``
            The counter was incremented (or the book did not exist — treated
            as a no-op success, matching the fire-and-forget contract).

        ``Err(AppError)``
            - ``AppError.UNAVAILABLE``  — transient I/O failure; the caller
              should NOT fail the request on this error.
            - ``AppError.INTERNAL``     — unexpected, non-retryable failure.

        Notes
        -----
        ─────
        Adapters MUST issue a single atomic ``UPDATE books SET views =
        views + 1 WHERE id = :id`` (or backend-equivalent) so concurrent
        readers never lose increments.  The method is intentionally
        best-effort: callers MUST treat an ``Err`` as non-fatal.
        """
        ...
