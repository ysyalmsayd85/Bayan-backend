"""Outbound Port — Audit Event Repository.

application/ports/repositories/audit_repo.py
──────────────────────────────────────────────────────────────────────────────

Defines the *pure interface* that any audit-log persistence adapter must
satisfy.  No SQL, no ORM, no file-I/O — only the contract.

Adapters live in ``infrastructure/adapters/`` and may target:
  * PostgreSQL  (``PostgresAuditRepo``)
  * SQLite      (``SqliteAuditRepo``)
  * Append-only log file  (``FileAuditRepo``)
  * In-memory list  (``InMemoryAuditRepo`` for tests)

Phase 3 — AuditEvent shape realignment
──────────────────────────────────────
This port now documents the **Phase 1 AuditEvent contract**:

    AuditEvent(
        id:        str,            # UUID hex, primary key
        actor_id:  UserId,         # who triggered the action
        action:    str,            # UPPER_SNAKE_CASE label
        metadata:  dict[str, Any], # structured diff / context (JSONB)
        timestamp: UtcDatetime,    # event time
    )

The legacy field vocabulary (``event_id`` / ``occurred_at`` / ``payload``)
is replaced by (``id`` / ``timestamp`` / ``metadata``).  This aligns the
port with the realigned ``domain.entities.audit_event`` and the application-
layer call sites in ``application.admin.*``.

Note for Phase 8: ``infrastructure/adapters/postgres_audit_repo.py`` still
references the legacy field names and is deliberately failing Mypy on its
own scope until Phase 8 rewires it to the new shape.

Design decisions
────────────────
``log_event`` accepts a fully-constructed ``AuditEvent`` domain entity.
The use-case layer is responsible for building the entity (with timestamp,
actor, action, metadata) before calling this port — persistence adapters
must never mutate or enrich the event.

``get_recent_events`` is intentionally scoped to a ``limit``-bounded read.
Full audit filtering / search belongs either in a dedicated query service
or in a richer ``AuditQueryPort`` introduced when the requirement emerges.

``log_event`` must behave as a *write-once append*:
  * Adapters must never update or delete existing audit rows.
  * The ``AuditEvent`` entity carries its own ``id`` (UUID); adapters must
    honour it as the primary key rather than generating a new one.
"""

from __future__ import annotations

from typing import Protocol, runtime_checkable

from domain.entities.audit_event import AuditEvent
from shared.errors import AppError
from shared.result import Result

__all__ = ["AuditRepo"]


@runtime_checkable
class AuditRepo(Protocol):
    """Outbound port for write-once audit event persistence.

    Implementations
    ───────────────
    ``infrastructure.adapters.postgres_audit_repo.PostgresAuditRepo``
        Appends rows to the ``admin_audit_log`` table; uses
        ``INSERT … ON CONFLICT DO NOTHING`` to enforce idempotency on
        ``id``.

    ``tests.fakes.fake_audit_repo.FakeAuditRepo``
        In-memory ``list[AuditEvent]`` accumulator; inspectable in tests
        via the ``.events`` attribute (not part of this port).
    """

    # ──────────────────────────────────────────────────────────────────────
    # Write
    # ──────────────────────────────────────────────────────────────────────

    async def log_event(
        self,
        event: AuditEvent,
    ) -> Result[None, AppError]:
        """Persist *event* as an immutable audit record.

        Parameters
        ----------
        ──────────
        event:
            Fully-constructed ``AuditEvent`` domain entity.  The entity
            carries all required fields (``id``, ``actor_id``, ``action``,
            ``metadata``, ``timestamp``); the adapter must store them
            verbatim without modification.

        Returns
        -------
        ───────
        ``Ok(None)``
            Event written successfully (or silently skipped under
            idempotent ON-CONFLICT-DO-NOTHING semantics — see Notes).

        ``Err(AppError)``
            - ``AppError.INVALID_INPUT`` — *event* fails invariant checks
              (e.g. ``id`` is empty, ``metadata`` is not JSON-serialisable,
              ``timestamp`` is far-future beyond accepted clock skew).
            - ``AppError.UNAVAILABLE``   — transient storage failure.
            - ``AppError.INTERNAL``      — unexpected, non-retryable failure.

        Notes
        -----
        ─────
        Immutability contract:
          Adapters MUST treat the audit log as append-only.  UPDATE and
          DELETE on existing rows are forbidden at the adapter level.  If
          the database schema enforces this via triggers or row-level
          security, document that in the adapter's module docstring.

        Idempotency:
          Use-cases may call ``log_event`` more than once with the same
          ``id`` in retry / at-least-once delivery scenarios.  Adapters
          SHOULD prefer idempotent INSERT semantics
          (``ON CONFLICT (id) DO NOTHING``) and return ``Ok(None)`` on
          duplicate — the chosen behaviour must be stated clearly in the
          concrete adapter.

        Transactional context:
          If the adapter participates in a broader database transaction
          (e.g. "save book AND log event atomically"), the transaction
          boundary is managed by the Unit-of-Work pattern at the use-case
          level and is *not* expressed in this port.

        """
        ...

    # ──────────────────────────────────────────────────────────────────────
    # Read
    # ──────────────────────────────────────────────────────────────────────

    async def get_recent_events(
        self,
        limit: int,
    ) -> Result[list[AuditEvent], AppError]:
        """Return the *limit* most recent audit events, newest first.

        Parameters
        ----------
        ──────────
        limit:
            Maximum number of events to return.  Must be ≥ 1 and ≤ a
            backend-configured ceiling (e.g. 1 000).  Adapters MUST surface
            ``AppError.INVALID_INPUT`` for out-of-range values rather than
            silently clamping — callers must be aware they passed an
            invalid argument.

        Returns
        -------
        ───────
        ``Ok(list[AuditEvent])``
            Audit events ordered by ``timestamp DESC`` (most recent first),
            secondary order by ``id DESC`` for deterministic tie-breaking.
            At most *limit* entries.  An empty list is a valid ``Ok([])``
            response on a freshly initialised system.

        ``Err(AppError)``
            - ``AppError.INVALID_INPUT`` — *limit* ≤ 0 or above the
              adapter-enforced ceiling.
            - ``AppError.UNAVAILABLE``   — transient storage failure.
            - ``AppError.INTERNAL``      — unexpected, non-retryable failure.

        Notes
        -----
        ─────
        Ordering contract:
          Adapters MUST issue ``ORDER BY timestamp DESC, id DESC``.  Python-
          side sorting is forbidden — it defeats the index and breaks
          consistency under pagination.

        Filtering:
          This method intentionally exposes no filter parameters
          (actor_id, action, time-range).  Filtered queries belong in a
          future ``AuditQueryPort`` introduced when the requirement
          emerges.

        """
        ...

    async def get_recent_admin_grant_event(
        self,
        target_user_id: str,
    ) -> Result[AuditEvent | None, AppError]:
        """Return the most recent ``ADMIN_GRANTED`` audit event for a user.

        F-6.6: Replaces the ``get_recent_events(limit=1000)`` + client-side
        scan pattern in the admin use cases with a single indexed query.

        Parameters
        ----------
        target_user_id:
            The user id to match against ``metadata.target_user_id``.

        Returns
        -------
        ``Ok(None)`` when no matching event exists, otherwise the newest
        matching event.  ``Err(AppError)`` on storage failure.
        """
        ...

    async def get_events_by_actor(
        self,
        actor_id: str,
        offset: int = 0,
        limit: int = 20,
    ) -> Result[tuple[list[AuditEvent], int], AppError]:
        """Return audit events for a specific actor with pagination.

        Parameters
        ----------
        actor_id:
            The actor identifier to filter by.
        offset:
            Number of events to skip (for pagination). Must be >= 0.
        limit:
            Maximum number of events to return. Must be >= 1.

        Returns
        -------
        ``Ok((list[AuditEvent], total))``
            A tuple of the events for the requested page and the total
            count of events for this actor.

        ``Err(AppError)``
            - ``AppError.INVALID_INPUT`` — offset < 0 or limit <= 0.
            - ``AppError.UNAVAILABLE``   — transient storage failure.
        """
        ...
