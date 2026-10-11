"""Outbound Port — BookRequest Aggregate Repository.

application/ports/repositories/book_request_repo.py
──────────────────────────────────────────────────────────────────────────────

Defines the *pure interface* that any BookRequest persistence adapter must
satisfy.  No SQL, no psycopg2, no ORM, no infrastructure concerns leak here.

Adapters live in ``infrastructure/adapters/`` and map between the
``BookRequest`` domain entity and the ``book_requests`` table described in
the legacy ``database.py``.

Phase 3 — DC-Cluster 6 activation
─────────────────────────────────
The four methods previously flagged as dead by vulture are formally
canonical port methods now and will be consumed by:

* ``find_by_user_and_book``  → Phase 6 ``request_book_use_case`` idempotency
                               guard.
* ``get_by_user``            → Phase 7 admin "user activity" view.
* ``count_by_status``        → Phase 7 ``get_system_stats_use_case``
                               (pending-requests tile).
* ``save_batch``             → Phase 17 dispatcher promoting PENDING →
                               QUEUED in one round-trip.

Domain entity reference
───────────────────────
``BookRequest`` (``domain.entities.book_request``)
  • ``id: RequestId``                — primary key / identity
  • ``user_id: UserId``              — requesting user
  • ``book_id: BookId``              — target book
  • ``status: RequestStatus``        — PENDING | QUEUED | PROCESSING |
                                       FULFILLED | FAILED
  • ``requested_at: UtcDatetime``    — immutable creation timestamp

``RequestStatus`` lifecycle
───────────────────────────
  PENDING → QUEUED → PROCESSING → FULFILLED
                               ↘ FAILED

  FULFILLED and FAILED are terminal states (``status.is_terminal == True``).
  No further transitions are legal once a terminal state is reached.

Architectural notes
───────────────────
- ``save`` is an *upsert* keyed on ``RequestId``.  Use-cases call
  ``request.with_status(new_status)`` (returns a new frozen entity) and
  then pass the result to ``save``.
- ``get_pending_requests`` returns only rows in ``PENDING`` status,
  ordered oldest-first, bounded by *limit*.  Drives the dispatcher.
- The UNIQUE(user_id, book_id) constraint is enforced at the adapter /
  database level.  The adapter must translate violations to
  ``AppError.CONFLICT``.
- There is no ``delete`` method — ``BookRequest`` records are permanent
  audit history.
"""

from __future__ import annotations

from typing import Protocol, runtime_checkable

from domain.entities.book_request import BookRequest, RequestStatus
from shared.errors import AppError
from shared.ids import BookId, RequestId, UserId
from shared.result import Result

__all__ = ["BookRequestRepo"]


@runtime_checkable
class BookRequestRepo(Protocol):
    """Outbound port for ``BookRequest`` aggregate persistence.

    Implementations
    ───────────────
    ``infrastructure.adapters.postgres_book_request_repo.PostgresBookRequestRepo``
        Reads/writes the ``book_requests`` table via ``asyncpg``.
        Enforces UNIQUE(user_id, book_id) at the DB layer and translates
        violations to ``AppError.CONFLICT``.

    ``tests.fakes.fake_book_request_repo.FakeBookRequestRepo``
        In-memory ``dict[RequestId, BookRequest]`` store; zero I/O, fully
        deterministic.
    """

    # ──────────────────────────────────────────────────────────────────────
    # Read
    # ──────────────────────────────────────────────────────────────────────

    async def get_by_id(
        self,
        request_id: RequestId,
    ) -> Result[BookRequest, AppError]:
        """Retrieve the ``BookRequest`` aggregate identified by *request_id*.

        Parameters
        ----------
        ──────────
        request_id:
            Strong identity scalar of the request to fetch.

        Returns
        -------
        ───────
        ``Ok(BookRequest)``
            The fully-hydrated entity in its current state, including the
            latest ``status`` and the immutable ``requested_at`` timestamp.
            Both active and terminal requests are returned — the caller
            decides whether the current status is actionable.

        ``Err(AppError)``
            - ``AppError.NOT_FOUND``   — no row exists for *request_id*.
            - ``AppError.UNAVAILABLE`` — transient storage failure.
            - ``AppError.INTERNAL``    — unexpected, non-retryable failure.

        """
        ...

    async def find_by_user_and_book(
        self,
        user_id: UserId,
        book_id: BookId | None,
    ) -> Result[BookRequest | None, AppError]:
        """Fetch the ``BookRequest`` for a specific ``(user_id, book_id)`` pair.

        When *book_id* is ``None``, matches requests that have no book
        reference (free-form requests per D7).

        Because the ``book_requests`` table enforces
        ``UNIQUE(user_id, book_id)``, at most one record can match.

        Parameters
        ----------
        ──────────
        user_id:
            The requesting user's domain identity.
        book_id:
            The target book's domain identity (``None`` for free-form).

        Returns
        -------
        ───────
        ``Ok(BookRequest)``
            The matching entity, regardless of its current ``status``.
        ``Ok(None)``
            No record exists for this ``(user_id, book_id)`` pair — the
            user has not yet requested this book.
        ``Err(AppError)``
            - ``AppError.UNAVAILABLE`` — transient storage failure.
            - ``AppError.INTERNAL``    — unexpected, non-retryable failure.

        Notes
        -----
        ─────
        Use-cases call this before ``save`` to surface an "already
        requested" message without relying solely on catching
        ``AppError.CONFLICT`` from the upsert path.

        """
        ...

    async def get_by_user(
        self,
        user_id: UserId,
        *,
        status: RequestStatus | None = None,
        limit: int = 50,
    ) -> Result[list[BookRequest], AppError]:
        """Return all ``BookRequest`` records belonging to *user_id*.

        Parameters
        ----------
        ──────────
        user_id:
            Filter to requests owned by this user.
        status:
            When provided, further filter to requests in this specific
            status.  When ``None``, all statuses are returned.
        limit:
            Maximum number of records to return.  Must be ≥ 1.  Adapters
            enforce an upper bound (recommended: 200) to prevent large
            reads.

        Returns
        -------
        ───────
        ``Ok(list[BookRequest])``
            Matching requests ordered by ``requested_at DESC`` (most recent
            first — useful for "my requests" UI).  May be empty.
        ``Err(AppError)``
            - ``AppError.INVALID_INPUT`` — *limit* ≤ 0.
            - ``AppError.UNAVAILABLE``   — transient storage failure.
            - ``AppError.INTERNAL``      — unexpected, non-retryable failure.

        """
        ...

    async def get_pending_requests(
        self,
        limit: int,
    ) -> Result[list[BookRequest], AppError]:
        """Return up to *limit* requests in ``PENDING`` status, oldest first.

        This method is the primary read path for the download-queue
        dispatcher use-case, which polls for pending requests and
        transitions them to ``QUEUED``.

        Parameters
        ----------
        ──────────
        limit:
            Maximum number of ``PENDING`` requests to return.  Must be ≥ 1.
            Adapters MUST surface ``AppError.INVALID_INPUT`` for
            ``limit ≤ 0`` — silent clamping is forbidden.

            A practical upper bound (e.g. 500) MAY be enforced by the
            adapter to prevent accidental full-table scans; if applied, it
            must be documented on the concrete adapter.

        Returns
        -------
        ───────
        ``Ok(list[BookRequest])``
            Requests with ``status == PENDING``, ordered by
            ``requested_at ASC`` (oldest first, FIFO queue semantics).
            An empty list is a valid ``Ok([])`` response.

        ``Err(AppError)``
            - ``AppError.INVALID_INPUT`` — *limit* ≤ 0.
            - ``AppError.UNAVAILABLE``   — transient storage failure.
            - ``AppError.INTERNAL``      — unexpected, non-retryable failure.

        Notes
        -----
        ─────
        Concurrency / race conditions:
          In a multi-instance deployment, two dispatcher instances may
          fetch the same pending requests concurrently.  Adapters that
          implement ``SELECT … FOR UPDATE SKIP LOCKED`` MUST document it
          explicitly.  This port does not express locking semantics.

        """
        ...

    async def get_pending_requests_for_book(
        self,
        book_id: BookId,
        limit: int = 500,
    ) -> Result[list[BookRequest], AppError]:
        """Return up to *limit* ``PENDING`` requests for one *book_id*, oldest first.

        Targeted counterpart to ``get_pending_requests``.  The latter returns the
        global PENDING backlog and forces callers to filter by ``book_id`` in
        memory; once that backlog exceeds the cap, a book's requesters past the
        cap are silently dropped.  This method pushes the ``book_id`` predicate
        into the query so the notification fan-out always sees every requester
        waiting on a specific book.

        Parameters
        ----------
        ──────────
        book_id:
            The target book whose pending requesters are returned.
        limit:
            Maximum rows.  Must be ≥ 1; adapters MUST surface
            ``AppError.INVALID_INPUT`` for ``limit ≤ 0`` and MAY enforce a
            practical upper bound (e.g. 500).

        Returns
        -------
        ───────
        ``Ok(list[BookRequest])``
            PENDING requests for *book_id*, ordered ``requested_at ASC``
            (oldest first).  An empty list is a valid ``Ok([])``.
        ``Err(AppError)``
            - ``AppError.INVALID_INPUT`` — *limit* ≤ 0.
            - ``AppError.UNAVAILABLE``   — transient storage failure.
            - ``AppError.INTERNAL``      — unexpected, non-retryable failure.

        Notes
        -----
        ─────
        Unlike ``get_pending_requests`` this is a pure read used to resolve a
        notification fan-out, NOT to claim work; adapters MUST NOT apply
        ``FOR UPDATE SKIP LOCKED`` here.

        """
        ...

    async def list_all(
        self,
        *,
        page: int = 1,
        page_size: int = 20,
        status: RequestStatus | None = None,
    ) -> Result[tuple[list[BookRequest], int], AppError]:
        """Return a paginated list of all book requests (admin view).

        Parameters
        ----------
        page:
            The page number (1-indexed).  Default 1.
        page_size:
            Number of requests per page.  Default 20, max 100.
        status:
            When provided, filter to requests in this status.

        Returns
        -------
        ``Ok((list[BookRequest], total))``
            A tuple of the request entities for the requested page and the
            total count across all pages.
        ``Err(AppError)``
            - ``AppError.INVALID_INPUT`` — *page* or *page_size* ≤ 0.
            - ``AppError.UNAVAILABLE``   — transient storage failure.
        """
        ...

    async def count_by_status(
        self,
        status: RequestStatus,
    ) -> Result[int, AppError]:
        """Return the total number of ``BookRequest`` records in *status*.

        Useful for admin dashboards (e.g. the "pending requests" counter in
        Phase 7's ``UserStatsDTO``) without fetching full entity graphs.

        Parameters
        ----------
        ──────────
        status:
            The ``RequestStatus`` to count.

        Returns
        -------
        ───────
        ``Ok(int)``
            Non-negative count of matching rows.

        ``Err(AppError)``
            - ``AppError.UNAVAILABLE`` — transient storage failure.
            - ``AppError.INTERNAL``    — unexpected, non-retryable failure.

        """
        ...

    async def count_by_user(
        self,
        user_id: UserId,
        *,
        status: RequestStatus | None = None,
    ) -> Result[int, AppError]:
        """Return the total number of requests made by *user_id*.

        Useful for pagination in ``GET /requests`` (D8 contract returns
        ``{requests, total}``).

        Parameters
        ----------
        ──────────
        user_id:
            The requesting user's domain identity.
        status:
            When set, only count requests in this status.

        Returns
        -------
        ───────
        ``Ok(int)``
            Non-negative count of matching rows.

        ``Err(AppError)``
            - ``AppError.UNAVAILABLE`` — transient storage failure.
            - ``AppError.INTERNAL``    — unexpected, non-retryable failure.

        """
        ...

    async def delete(
        self,
        request_id: RequestId,
    ) -> Result[None, AppError]:
        """Delete the ``BookRequest`` identified by *request_id*.

        Only PENDING requests may be deleted (enforced by the use-case).
        Deleted requests are permanently removed — there is no soft-delete.

        Parameters
        ----------
        ──────────
        request_id:
            The request to remove.

        Returns
        -------
        ───────
        ``Ok(None)``
            Row deleted successfully.

        ``Err(AppError)``
            - ``AppError.NOT_FOUND``     — no row exists for *request_id*.
            - ``AppError.UNAVAILABLE``   — transient storage failure.
            - ``AppError.INTERNAL``      — unexpected, non-retryable failure.

        """
        ...

    # ──────────────────────────────────────────────────────────────────────
    # Write
    # ──────────────────────────────────────────────────────────────────────

    async def save(
        self,
        request: BookRequest,
    ) -> Result[None, AppError]:
        """Persist *request*, inserting a new row or updating the existing one.

        This is the single write path for the ``BookRequest`` aggregate.
        All state transitions are expressed via
        ``BookRequest.with_status()``, which returns a new frozen entity;
        callers pass that entity here.

        Parameters
        ----------
        ──────────
        request:
            The ``BookRequest`` entity to persist.  ``request.id`` is the
            natural primary key and upsert conflict target.

        Returns
        -------
        ───────
        ``Ok(None)``
            Row inserted or updated successfully.

        ``Err(AppError)``
            - ``AppError.CONFLICT``     — UNIQUE(user_id, book_id) violation;
              use-cases must surface "You have already requested this book".
            - ``AppError.INVALID_INPUT``— required field absent / illegal
              status transition (if enforced by DB constraint).
            - ``AppError.UNAVAILABLE``  — transient storage failure.
            - ``AppError.INTERNAL``     — unexpected, non-retryable failure.

        Notes
        -----
        ─────
        Upsert semantics:
          Adapters MUST use ``INSERT … ON CONFLICT (id) DO UPDATE SET …``
          (or equivalent).  The conflict target is ``id`` (``RequestId``),
          not ``(user_id, book_id)`` — the latter is a uniqueness
          constraint, not an upsert key.

        Immutability of ``requested_at``:
          Adapters MUST NOT overwrite the ``requested_at`` column during an
          UPDATE.  Use ``DO UPDATE SET status = EXCLUDED.status``.

        """
        ...

    async def save_batch(
        self,
        requests: list[BookRequest],
    ) -> Result[None, AppError]:
        """Persist multiple ``BookRequest`` entities in a single operation.

        Semantically equivalent to calling ``save`` for each entity in
        *requests*, but adapters are encouraged to implement this as a
        single bulk-upsert statement for efficiency.

        Parameters
        ----------
        ──────────
        requests:
            List of ``BookRequest`` entities to upsert.  An empty list is a
            no-op that returns ``Ok(None)``.

        Returns
        -------
        ───────
        ``Ok(None)``
            All rows upserted successfully.

        ``Err(AppError)``
            - ``AppError.CONFLICT``    — at least one entity violated
              ``UNIQUE(user_id, book_id)``.
            - ``AppError.UNAVAILABLE`` — transient storage failure.
            - ``AppError.INTERNAL``    — unexpected, non-retryable failure.

        Notes
        -----
        ─────
        The primary use-case is the dispatcher promoting a batch of
        PENDING → QUEUED requests in one round-trip, reducing database
        latency under high throughput.

        """
        ...
