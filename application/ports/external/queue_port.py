"""Queue port — outbound port for the harvest-job queue.

application/ports/external/queue_port.py
──────────────────────────────────────────────────────────────────────────────

Architectural contract
──────────────────────
* This module contains *only* a Protocol and its supporting types.
* Zero infrastructure imports (no Redis, Celery, SQS, …).
* Zero SQL or ORM references.
* All concrete adapters (RedisMQ, SQS, in-memory stub, …) live in
  the ``infrastructure/`` package and reference this interface —
  never the reverse.

Phase 4 changes
───────────────
* ☠️ DC-Cluster 6 — ``QueuePort.enqueue_harvest`` and the
  ``SourceKind`` members ``DAILY_DISCOVERY``,
  ``RECOMMENDATION_ENGINE``, ``ADMIN_BACKFILL``, ``RETRY`` are
  formally canonical.  Phase 7 ``harvest_book_use_case`` and the
  Phase 17 worker consume them.
* ``enqueue_harvest`` is now ``async`` — every other outbound port
  in this layer is async, and queue I/O (Redis, SQS, …) is
  inherently I/O-bound.  Sync signature was the relic; async aligns
  with the rest of the system and unblocks Phase 6 use-cases.
* Error channel changed from ``Result[QueueId, Exception]`` to
  ``Result[QueueId, AppError]`` for consistency with every other
  port and with the Phase 0 functional Result API.  Use-cases now
  pattern-match on a single, stable error vocabulary.

C-A16 compliance
────────────────
``SourceKind`` is defined **natively in this module** so the port
owns the vocabulary for what can trigger a harvest.  Use-cases and
adapters import it from here; nothing in the domain needs to know
about queuing concepts.

Monadic returns
───────────────
``enqueue_harvest`` returns ``Result[QueueId, AppError]``:

  * ``Ok(QueueId)``   — the job was accepted; caller has a handle for
                        tracking.
  * ``Err(AppError)`` — the queue rejected the job (back-pressure,
                        quota, serialisation failure, …); the
                        use-case decides whether to retry, log, or
                        surface to the user.

Caller never has to catch exceptions from this method — failures
are values.
"""

from __future__ import annotations

from enum import StrEnum, unique
from typing import Protocol, runtime_checkable

from shared.errors import AppError
from shared.ids import BookId, QueueId
from shared.result import Result

__all__ = ["QueuePort", "SourceKind"]


# ── SourceKind ────────────────────────────────────────────────────────────────


@unique
class SourceKind(StrEnum):
    """Describes what triggered a harvest-job enqueue.

    Why a str Enum?
    ───────────────
    String-valued members serialise transparently to / from JSON and
    message payloads without a custom encoder, which simplifies
    adapter code that must embed the source in the queue message
    body.

    Members
    ───────
    USER_REQUEST
        A user explicitly asked for this book to be harvested
        (e.g. via the web UI, the API, or a Telegram request flow).

    DAILY_DISCOVERY
        The background discovery job identified a candidate book
        during its regular catalogue sweep.  Activated by Phase 17
        worker.

    RECOMMENDATION_ENGINE
        The recommendation service nominated this book for
        pre-fetching so it is ready before the user encounters it.
        Activated by Phase 6 ``chat_use_case`` recommendation route.

    ADMIN_BACKFILL
        An admin-initiated bulk backfill operation (re-harvest after
        a provider migration, data-quality fix, etc.).  Activated by
        Phase 7 admin tools.

    RETRY
        A previously failed harvest being re-enqueued by the retry
        policy.  Carries the same ``BookId`` so adapters can
        deduplicate if needed.  Activated by Phase 7
        ``harvest_book_use_case`` failure path.
    """

    USER_REQUEST = "user_request"
    DAILY_DISCOVERY = "daily_discovery"
    RECOMMENDATION_ENGINE = "recommendation_engine"
    ADMIN_BACKFILL = "admin_backfill"
    RETRY = "retry"


# ── QueuePort ─────────────────────────────────────────────────────────────────


@runtime_checkable
class QueuePort(Protocol):
    """Outbound port: enqueue harvest jobs onto an abstract job queue.

    Use-cases depend on this Protocol; infrastructure adapters
    implement it.  The ``@runtime_checkable`` decorator allows
    ``isinstance(adapter, QueuePort)`` checks in tests and wiring
    code without importing concrete types.

    Implementing classes must satisfy the structural sub-type: they
    need only provide ``enqueue_harvest`` with the exact signature
    below.  No base-class inheritance is required.

    Example:
    ───────
    .. code-block:: python

        # In a use-case:
        class RequestBookUseCase:
            def __init__(self, queue: QueuePort) -> None:
                self._queue = queue

            async def __call__(
                self, dto: BookRequestDTO,
            ) -> Result[QueueId, AppError]:
                book_id = BookId(dto.preferred_identifier())
                return await self._queue.enqueue_harvest(
                    book_id=book_id,
                    source=SourceKind.USER_REQUEST,
                    priority=dto.priority.value,
                )

    """

    async def enqueue_harvest(
        self,
        book_id: BookId,
        source: SourceKind,
        priority: int,
    ) -> Result[QueueId, AppError]:
        """Submit a harvest job to the queue.

        Parameters
        ----------
        ──────────
        book_id:
            The domain identifier of the book to be harvested.
            Adapters are responsible for serialising this into the
            queue message format.
        source:
            Why this harvest is being requested.  Adapters MAY use
            this to route jobs to dedicated sub-queues or to apply
            different TTLs.
        priority:
            Integer priority hint (higher → more urgent).  Adapters
            map this to their own priority scheme (e.g. Redis
            sorted-set scores, SQS message attributes).  Recommended
            range: 1–20 matching ``RequestPriority`` values, but the
            port does not enforce bounds.

        Returns
        -------
        ───────
        ``Ok(QueueId)``
            The job was accepted by the underlying queue and will be
            picked up by a worker.  The returned ``QueueId`` is the
            caller's handle for status queries or cancellation in a
            future port revision.

        ``Err(AppError)``
            - ``AppError.INVALID_INPUT`` — *priority* out of bounds,
              or *book_id* failed adapter-side validation.
            - ``AppError.UNAVAILABLE``   — queue backend unreachable
              or timed out.
            - ``AppError.RATE_LIMITED``  — back-pressure / quota
              exceeded; the caller may retry after a back-off.
            - ``AppError.CONFLICT``      — a non-terminal job for this
              ``book_id`` already exists (if the adapter enforces
              de-duplication).
            - ``AppError.EXTERNAL_ERROR``— upstream broker returned a
              well-formed error response.
            - ``AppError.INTERNAL``      — unexpected, non-retryable
              failure (serialisation error, etc.).

        Notes
        -----
        ─────
        Idempotency:
          Adapters MAY de-duplicate jobs on ``(book_id, source)`` so
          that retry storms do not produce piles of identical work
          items.  When de-duplication kicks in, the adapter returns
          ``Err(AppError.CONFLICT)`` so the caller can decide whether
          to surface the duplicate or treat it as a successful
          no-op.

        Acknowledgement contract:
          ``Ok(QueueId)`` only guarantees that the broker has
          accepted the message — *not* that a worker has picked it
          up.  Workers signal progress through ``DailyQueueRepo``
          state transitions, not through this port.

        """
        ...
