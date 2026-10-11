"""Outbound Port — Admin Aggregate Repository.

application/ports/repositories/admin_repo.py
──────────────────────────────────────────────────────────────────────────────

Defines the *pure interface* that any Admin persistence adapter must
satisfy.  No SQL, no psycopg2, no ORM, no infrastructure concerns leak into
this module.

Adapters live in ``infrastructure/adapters/`` and map between the
``Admin`` domain entity and the ``admins`` database table.

Domain entity reference
───────────────────────
``Admin`` (``domain.entities.admin``)
  • ``user_id: UserId``                    — primary key / identity
  • ``username: Optional[str]``
  • ``full_name: Optional[str]``
  • ``role: AdminRole``                    — SUPER_ADMIN | SUB_ADMIN
  • ``permissions: frozenset[Permission]`` — stored as JSONB ``{key: bool}``
  • ``added_by: Optional[UserId]``
  • ``added_at: UtcDatetime``
  • ``is_active: bool``                    — soft-delete flag

Architectural notes
───────────────────
- ``save`` is an *upsert*: both INSERT (new Admin) and UPDATE (mutation
  result of ``.grant()``, ``.revoke()``, ``.deactivate()``) flow through
  the same method.  The adapter uses ``user_id`` as the conflict target.
- ``is_active`` is the soft-delete column.  There is intentionally no
  ``delete`` method — hard deletion of admin records is forbidden by the
  domain.  Use ``Admin.deactivate() → save()``.
- ``get_all_active`` returns only rows where ``is_active = TRUE``.
- Infrastructure adapters serialise ``frozenset[Permission]`` to/from the
  JSONB ``{key: bool}`` shape via ``Permission.from_dict`` (Phase 2);
  the domain entity is never aware of this mapping.
- ``pin_hash`` / ``pin_salt`` are infrastructure columns intentionally
  absent from the ``Admin`` domain entity.
"""

from __future__ import annotations

from typing import Protocol, runtime_checkable

from domain.entities.admin import Admin
from shared.errors import AppError
from shared.ids import UserId
from shared.result import Result

__all__ = ["AdminRepo"]


@runtime_checkable
class AdminRepo(Protocol):
    """Outbound port for ``Admin`` aggregate persistence.

    Implementations
    ───────────────
    ``infrastructure.adapters.postgres_admin_repo.PostgresAdminRepo``
        Reads/writes the ``admins`` table via ``asyncpg``.  Serialises
        ``frozenset[Permission]`` ↔ JSONB.

    ``tests.fakes.fake_admin_repo.FakeAdminRepo``
        In-memory ``dict[UserId, Admin]`` store; zero I/O, fully
        deterministic.
    """

    # ──────────────────────────────────────────────────────────────────────
    # Read
    # ──────────────────────────────────────────────────────────────────────

    async def get_by_id(
        self,
        user_id: UserId,
    ) -> Result[Admin, AppError]:
        """Retrieve the ``Admin`` aggregate identified by *user_id*.

        Parameters
        ----------
        ──────────
        user_id:
            Strong identity scalar of the admin to fetch.

        Returns
        -------
        ───────
        ``Ok(Admin)``
            The fully-hydrated entity, including its current ``permissions``
            set and ``is_active`` flag.  Both active *and* inactive admins
            are returned — the caller is responsible for checking
            ``admin.is_active`` when active-only semantics are needed.

        ``Err(AppError)``
            - ``AppError.NOT_FOUND``   — no row exists for *user_id*.
            - ``AppError.UNAVAILABLE`` — transient storage failure.
            - ``AppError.INTERNAL``    — unexpected, non-retryable failure.

        Notes
        -----
        ─────
        This method returns *both* active and inactive admins
        intentionally.  Silently filtering here would hide deactivated-
        admin scenarios from use-cases that explicitly need to handle them
        (e.g. "admin tried to log in but is deactivated → show specific
        error").

        """
        ...

    async def get_all_active(self) -> Result[list[Admin], AppError]:
        """Return all admins whose ``is_active`` flag is ``True``.

        Returns
        -------
        ───────
        ``Ok(list[Admin])``
            Active ``Admin`` entities.  An empty list is a valid ``Ok([])``
            response — it means no admins have been provisioned yet (e.g.
            a freshly initialised system).

        ``Err(AppError)``
            - ``AppError.UNAVAILABLE`` — transient storage failure.
            - ``AppError.INTERNAL``    — unexpected, non-retryable failure.

        Notes
        -----
        ─────
        Ordering:
          No ordering guarantee at the port level.  Adapters may order by
          ``added_at ASC`` for deterministic test output, but use-cases
          must not rely on a particular order.

        Scale:
          Unbounded ``SELECT … WHERE is_active = TRUE``.  Appropriate for
          admin panels where the total number of admins is small
          (typically < 100).  Introduce a paginated ``list_active`` method
          when the corpus grows.

        Inactive admins:
          Rows where ``is_active = FALSE`` are unconditionally excluded.

        """
        ...

    # ──────────────────────────────────────────────────────────────────────
    # Write
    # ──────────────────────────────────────────────────────────────────────

    async def save(
        self,
        admin: Admin,
    ) -> Result[None, AppError]:
        """Persist *admin*, inserting a new row or updating the existing one.

        This is the single write path for the ``Admin`` aggregate.  All
        domain mutations (``grant``, ``revoke``, ``deactivate``) produce a
        *new* ``Admin`` value (frozen dataclass) that callers pass back
        through ``save``.

        Parameters
        ----------
        ──────────
        admin:
            The ``Admin`` entity to persist.  ``admin.user_id`` is the
            natural primary key and conflict target for upsert logic.

        Returns
        -------
        ───────
        ``Ok(None)``
            Row inserted or updated successfully.

        ``Err(AppError)``
            - ``AppError.INVALID_INPUT`` — *admin* fails internal invariant
              checks imposed by the adapter.
            - ``AppError.UNAVAILABLE``   — transient storage failure.
            - ``AppError.INTERNAL``      — unexpected, non-retryable failure.

        Notes
        -----
        ─────
        Upsert semantics:
          Adapters MUST use ``INSERT … ON CONFLICT (user_id) DO UPDATE
          SET …`` (or equivalent) rather than a separate
          SELECT-then-INSERT/UPDATE round-trip.

        Immutability contract:
          ``Admin`` is ``frozen=True``; the entity passed in is never
          mutated.

        Serialisation responsibility:
          The adapter converts:
          * ``frozenset[Permission]``  ↔  JSONB ``{key: bool}``
          * ``AdminRole``              ↔  ``VARCHAR`` / ``TEXT``
          * ``UtcDatetime``            ↔  ``TIMESTAMPTZ``
          * ``Optional[UserId]``       ↔  nullable ``BIGINT``

        Hard-delete is intentionally absent:
          Use ``Admin.deactivate() → save()`` instead.

        """
        ...
