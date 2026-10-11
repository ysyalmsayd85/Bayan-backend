"""Outbound Port — Daily Processing Queue Repository.

application/ports/repositories/daily_queue_repo.py
──────────────────────────────────────────────────────────────────────────────

Defines the *pure interface* that any daily-queue persistence adapter must
satisfy.  No SQL, no psycopg2, no ORM, no infrastructure concerns leak here.

Adapters live in ``infrastructure/adapters/`` and map between the
``DailyQueueItem`` domain entity and the ``daily_download_queue`` table.

Phase 3 reconciliation (Roadmap C-6)
────────────────────────────────────
The contract exposes ``get_next_batch`` as the *single* canonical batch-read
method.  ``pop_next`` is intentionally NOT part of this port — it remains an
adapter-level optimisation in ``postgres_daily_queue_repo`` for callers that
want a single-item claim-and-mark transaction, but the worker (Phase 17)
calls ``get_next_batch`` exclusively.  This eliminates the previous
worker-vs-port mismatch flagged in DC-Cluster 6.

Phase 19 — Retry mechanism
──────────────────────────
Added ``increment_retries`` to the port contract.  This method atomically
increments the ``retries`` counter for a queue item and returns the new count
so the caller can decide whether to re-queue (retries < MAX_RETRIES) or
permanently reject the item (retries >= MAX_RETRIES).

The status-transition pattern after a harvest failure is:
  1. Call ``increment_retries(queue_id)`` → receive new retry count.
  2. If new_retries < MAX_RETRIES:
       call ``mark_status(queue_id, RequestStatus.QUEUED)``  ← worker will retry
  3. Else:
       call ``mark_status(queue_id, RequestStatus.REJECTED)`` ← give up permanently

``increment_retries`` is intentionally separate from ``mark_status`` so that:
  a. The retry counter is updated atomically in its own statement.
  b. The caller retains full control over the subsequent status transition.
  c. Adapter-level SQL remains simple and auditable.

Domain entity reference
───────────────────────
``DailyQueueItem`` (``domain.entities.daily_queue_item``)
  • ``id: QueueId``              — unique queue-slot identifier (PK)
  • ``book_id: BookId``          — the book being processed
  • ``source: str``              — origin tag (``"manual"``,
                                   ``"mass_import"``, ``"telegram_request"``,
                                   ``"daily_discovery"``)
  • ``status: RequestStatus``    — reuses the ``BookRequest`` lifecycle:
                                   PENDING | QUEUED | PROCESSING |
                                   FULFILLED | FAILED | REJECTED

``RequestStatus`` lifecycle for queue items (Phase 19 updated)
──────────────────────────────────────────────────────────────
  QUEUED → PROCESSING → FULFILLED
                     ↘ FAILED → QUEUED (retry, retries < MAX)
                              ↘ REJECTED (permanent, retries >= MAX)

  FULFILLED and REJECTED are terminal states (``status.is_terminal == True``).
  FAILED is now a transient state: the worker re-queues failed items via
  ``increment_retries`` + ``mark_status``.

Note on PENDING
───────────────
PENDING is used exclusively in the ``book_requests`` table.  The
``daily_download_queue`` table uses QUEUED as the initial status.  Callers
(``RequestBookUseCase``) must create ``DailyQueueItem`` with
``status=RequestStatus.QUEUED``.  The ``get_next_batch`` query filters on
``status = 'queued'`` (changed from 'pending' in Phase 19).

Architectural notes
───────────────────
This port is the backbone of the asynchronous download pipeline:

  1. A producer (admin action, mass-import job, or daily-discovery worker)
     calls ``enqueue`` to add a book to the daily pipeline.
  2. The dispatcher use-case calls ``get_next_batch`` in a polling loop to
     claim QUEUED items, transitioning them to PROCESSING.
  3. The download worker calls ``mark_status`` to drive items through
     QUEUED → PROCESSING → FULFILLED | FAILED.
  4. On FAILED, the worker calls ``increment_retries`` then either
     re-queues (QUEUED) or rejects (REJECTED) based on the returned count.

Concurrency contract
────────────────────
``get_next_batch`` operates in potentially concurrent environments.
Adapters MUST implement skip-locked or equivalent optimistic-concurrency
semantics to prevent two workers from claiming the same item.  This is an
adapter-level concern; the port expresses only the intent.

``mark_status`` is the *only* sanctioned state-mutation path for status.
``increment_retries`` is the *only* sanctioned path for mutating the retries
counter.  There is no ``update`` method — partial mutations are forbidden.
"""

from __future__ import annotations

from typing import Protocol, runtime_checkable

from domain.entities.book_request import RequestStatus
from domain.entities.daily_queue_item import DailyQueueItem
from shared.errors import AppError
from shared.ids import QueueId
from shared.result import Result

__all__ = ["DailyQueueRepo"]


@runtime_checkable
class DailyQueueRepo(Protocol):
    """Outbound port for ``DailyQueueItem`` aggregate persistence.

    Implementations
    ───────────────
    ``infrastructure.adapters.postgres_daily_queue_repo.PostgresDailyQueueRepo``
        Reads/writes the ``daily_download_queue`` table.  Uses
        ``SELECT … FOR UPDATE SKIP LOCKED`` in ``get_next_batch`` to prevent
        duplicate processing across concurrent workers.

    ``tests.fakes.fake_daily_queue_repo.FakeDailyQueueRepo``
        In-memory ``list[DailyQueueItem]`` store; zero I/O, fully
        deterministic.
    """

    # ──────────────────────────────────────────────────────────────────────
    # Write
    # ──────────────────────────────────────────────────────────────────────

    async def enqueue(
        self,
        item: DailyQueueItem,
    ) -> Result[None, AppError]:
        """Insert *item* into the daily processing queue.

        This is the sole entry point for adding work to the pipeline.
        Callers (admin handlers, mass-import jobs, daily-discovery worker,
        ``telegram_request`` fulfillment use-cases) construct a
        ``DailyQueueItem`` with ``status=RequestStatus.QUEUED`` and pass it
        here.

        Parameters
        ----------
        ──────────
        item:
            A fully-constructed ``DailyQueueItem``.  The entity's ``id``
            (``QueueId``) is the primary key; callers are responsible for
            generating a collision-resistant ID (UUID4 recommended) before
            calling this method.

            ``item.status`` SHOULD be ``RequestStatus.QUEUED`` at enqueue
            time (Phase 19: changed from PENDING — PENDING is now reserved
            for the ``book_requests`` table only).  Adapters that enforce
            this invariant via a CHECK constraint must surface
            ``AppError.INVALID_INPUT`` for items in any other initial status.

        Returns
        -------
        ───────
        ``Ok(None)``
            Item inserted successfully; visible to the next
            ``get_next_batch`` poll.

        ``Err(AppError)``
            - ``AppError.CONFLICT``      — duplicate ``QueueId``, or a row
              with the same ``book_id`` and a non-terminal status already
              exists (if the adapter enforces the partial unique index on
              ``book_id WHERE status NOT IN ('fulfilled','failed','rejected')``).
            - ``AppError.INVALID_INPUT`` — *item.status* is not ``QUEUED``
              at enqueue time, or FK / CHECK violation.
            - ``AppError.UNAVAILABLE``   — transient storage failure.
            - ``AppError.INTERNAL``      — unexpected, non-retryable failure.

        Notes
        -----
        ─────
        Idempotency:
          ``enqueue`` is *not* guaranteed to be idempotent on ``book_id``.
          The ``CONFLICT`` return gives callers the information to decide
          whether to skip or surface the duplicate.

        """
        ...

    async def mark_status(
        self,
        queue_id: QueueId,
        status: RequestStatus,
    ) -> Result[None, AppError]:
        """Transition the queue item identified by *queue_id* to *status*.

        This is the *only* sanctioned mutation path for queue-item state.
        Rather than accepting a full ``DailyQueueItem`` entity (which would
        risk stale-read overwrites in concurrent workers), this method
        accepts only the primary key and the target status — making the
        atomic column-level update explicit at the port boundary.

        Parameters
        ----------
        ──────────
        queue_id:
            Strong identity of the queue slot to update.
        status:
            The target ``RequestStatus``.  Lifecycle transitions are
            validated either by the adapter (via DB constraint/trigger) or
            by the use-case layer; the port itself does not enforce them.

        Returns
        -------
        ───────
        ``Ok(None)``
            Status updated successfully.

        ``Err(AppError)``
            - ``AppError.NOT_FOUND``     — no row with this ``queue_id``.
            - ``AppError.CONFLICT``      — item is already in a terminal
              state (FULFILLED or REJECTED) and cannot be re-transitioned.
            - ``AppError.INVALID_INPUT`` — illegal target status (DB CHECK
              constraint).
            - ``AppError.UNAVAILABLE``   — transient storage failure.
            - ``AppError.INTERNAL``      — unexpected, non-retryable failure.

        Notes
        -----
        ─────
        Atomicity:
          Adapters MUST issue a single UPDATE statement.  Read-modify-write
          (SELECT-then-UPDATE) creates a TOCTOU race in concurrent
          deployments.

        Worker identity:
          If claiming traceability is required, introduce a
          ``claim(queue_id, worker_id)`` method in a future port revision
          rather than overloading this one.

        """
        ...

    async def increment_retries(
        self,
        queue_id: QueueId,
    ) -> Result[int, AppError]:
        """Atomically increment the ``retries`` counter and return the new value.

        This is the *only* sanctioned mutation path for the retry counter.
        The caller uses the returned count to decide the next status
        transition:

          new_count < MAX_RETRIES  → mark_status(queue_id, QUEUED)   (retry)
          new_count >= MAX_RETRIES → mark_status(queue_id, REJECTED)  (give up)

        This method deliberately does NOT alter ``status`` — the caller
        retains full control over the subsequent state transition.  Keeping
        the two mutations separate makes each statement simple, auditable,
        and unit-testable in isolation.

        Parameters
        ----------
        ──────────
        queue_id:
            Strong identity of the queue slot whose retries counter to bump.

        Returns
        -------
        ───────
        ``Ok(int)``
            The new ``retries`` value after the increment (i.e. old + 1).
            A value of ``1`` means this is the first retry.

        ``Err(AppError)``
            - ``AppError.NOT_FOUND``   — no row with this ``queue_id``.
            - ``AppError.UNAVAILABLE`` — transient storage failure.
            - ``AppError.INTERNAL``    — unexpected, non-retryable failure.

        Notes
        -----
        ─────
        Atomicity:
          Adapters MUST use a single ``UPDATE … RETURNING retries`` statement
          (or equivalent).  Read-modify-write (SELECT retries, then UPDATE)
          creates a TOCTOU race in concurrent deployments.

        DB schema requirement:
          The ``daily_download_queue`` table must have a
          ``retries INTEGER NOT NULL DEFAULT 0`` column.  Migration SQL::

            ALTER TABLE daily_download_queue
              ADD COLUMN IF NOT EXISTS retries INTEGER NOT NULL DEFAULT 0;

        """
        ...

    # ──────────────────────────────────────────────────────────────────────
    # Read
    # ──────────────────────────────────────────────────────────────────────

    async def get_next_batch(
        self,
        limit: int,
    ) -> Result[list[DailyQueueItem], AppError]:
        """Atomically claim and return up to *limit* items, oldest first.

        Items are claimed in a single ``UPDATE … SET status = 'processing' …
        RETURNING`` statement so the SKIP-LOCKED row lock is never released
        before the claim is durable.  Returned items have
        ``status == RequestStatus.PROCESSING``.

        This is the primary read path for the dispatcher use-case
        (Phase 17 ``worker_main``), which polls the queue and hands items to
        download workers.

        Parameters
        ----------
        ──────────
        limit:
            Maximum number of QUEUED items to return.  Must be ≥ 1.
            Adapters MUST surface ``AppError.INVALID_INPUT`` for
            ``limit ≤ 0`` — silent clamping is forbidden.

            A practical upper bound (e.g. 100) MAY be enforced by the
            adapter to prevent accidental full-table scans; if applied, it
            must be documented on the concrete adapter.

        Returns
        -------
        ───────
        ``Ok(list[DailyQueueItem])``
            Queue items with ``status == RequestStatus.QUEUED``, ordered
            by insertion order (oldest first — FIFO semantics).  At most
            *limit* entries; fewer is normal when the queue has fewer
            items.

            An empty list (``Ok([])``) means the queue is currently
            drained; the dispatcher should back off before polling again.

        ``Err(AppError)``
            - ``AppError.INVALID_INPUT`` — *limit* ≤ 0 or above the
              adapter-enforced ceiling.
            - ``AppError.UNAVAILABLE``   — transient storage failure.
            - ``AppError.INTERNAL``      — unexpected, non-retryable failure.

        Notes
        -----
        ─────
        Status filter:
          Only ``RequestStatus.QUEUED`` items are returned.  Items in
          PROCESSING, FULFILLED, FAILED, or REJECTED are excluded.

        Concurrency contract:
          Adapters operating in multi-worker deployments MUST use
          ``SELECT … FOR UPDATE SKIP LOCKED`` (or equivalent) so that
          concurrent dispatcher instances receive disjoint batches.  This
          locking strategy must be documented on the concrete adapter.

        """
        ...
