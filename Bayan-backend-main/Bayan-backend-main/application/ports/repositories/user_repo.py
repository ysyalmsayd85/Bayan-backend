"""UserRepo — outbound repository port for the User aggregate.

application/ports/repositories/user_repo.py
──────────────────────────────────────────────────────────────────────────────

Architectural contract
──────────────────────
- Pure ``typing.Protocol``.  No SQL, no ORM, no psycopg2, no SQLAlchemy.
- Every method returns ``Result[T, AppError]``.
- Accepts and returns domain entities (``User``, ``UserProfile``) and strong
  IDs (``UserId``).

Phase 3 changes
───────────────
* Added ``get_count`` and ``get_banned_count`` (resolves C-6 — Phase 7
  ``get_system_stats_use_case`` calls these).
* Removed unused ``ABC``/``abstractmethod``/``Optional`` imports (Roadmap
  Low-priority cleanup, audit report 50–51).

C-A10 compliance
────────────────
``get_user_preferences`` returns ``Result[UserProfile, AppError]`` rather than
``Result[dict[str, Any], AppError]``.  Callers that need a raw ``dict`` (e.g.
for JSON serialisation) convert at the presenter boundary — not in the
repository.

Failure semantics
─────────────────
``get_by_id``
    ``Err(AppError.NOT_FOUND)`` when the user does not exist;
    ``Err(AppError.UNAVAILABLE)`` on transient storage failure.

``save``
    Upsert semantics — creates or updates.  ``Err(AppError.CONFLICT)`` when
    an external uniqueness constraint is violated.

``get_user_preferences``
    ``Err(AppError.NOT_FOUND)`` when the user has no stored preferences yet
    (adapters MAY return a default ``UserProfile`` instead — document the
    choice in the adapter).
    ``Err(AppError.UNAVAILABLE)`` on storage failure.

``get_count`` / ``get_banned_count``
    ``Err(AppError.UNAVAILABLE)`` on transient storage failure;
    ``Err(AppError.INTERNAL)`` on unexpected failure.
"""

from __future__ import annotations

from datetime import datetime
from typing import Protocol, runtime_checkable

from domain.entities.user import User
from domain.entities.user_profile import UserProfile
from shared.errors import AppError
from shared.ids import UserId
from shared.result import Result

__all__ = ["UserRepo"]


@runtime_checkable
class UserRepo(Protocol):
    """Outbound port: persistence operations for the ``User`` aggregate root.

    ``@runtime_checkable`` allows ``isinstance(adapter, UserRepo)`` in DI
    wiring and integration tests without importing any concrete adapter.

    Implementing classes reside in ``infrastructure/adapters/`` and must
    satisfy the structural sub-type — no base-class inheritance is required
    or desired.

    .. code-block:: python

        class PostgresUserRepo:
            async def get_by_id(self, user_id: UserId) -> Result[User, AppError]: ...
            async def save(self, user: User) -> Result[None, AppError]: ...
            async def get_user_preferences(
                self, user_id: UserId
            ) -> Result[UserProfile, AppError]: ...
            async def get_count(self) -> Result[int, AppError]: ...
            async def get_banned_count(self) -> Result[int, AppError]: ...
    """

    # ── queries ───────────────────────────────────────────────────────────

    async def get_count_created_since(
        self,
        since: datetime,
    ) -> Result[int, AppError]:
        """Return the number of users created since *since* (UTC).

        Parameters
        ----------
        since:
            The cutoff datetime (UTC).  Users whose ``created_at`` is
            greater than or equal to this value are counted.

        Returns
        -------
        ``Ok(int)``
            Non-negative count of users created since *since*.
        ``Err(AppError)``
            - ``AppError.UNAVAILABLE`` — transient storage failure.
        """
        ...

    async def list_users(
        self,
        *,
        page: int = 1,
        page_size: int = 20,
    ) -> Result[tuple[list[User], int], AppError]:
        """Return a paginated list of all users with total count.

        Parameters
        ----------
        page:
            The page number (1-indexed).  Default 1.
        page_size:
            Number of users per page.  Default 20, max 100.

        Returns
        -------
        ``Ok((list[User], total))``
            A tuple of the user entities for the requested page and the
            total count across all pages.

        ``Err(AppError)``
            - ``AppError.INVALID_INPUT`` — *page* or *page_size* ≤ 0.
            - ``AppError.UNAVAILABLE``   — transient storage failure.
        """
        ...

    async def get_by_email(
        self,
        email: str,
    ) -> Result[User, AppError]:
        """Look up a user account by verified email address.

        Parameters
        ----------
        email:
            The email address to search for (case-insensitive).

        Returns
        -------
        ``Ok(User)``
            The matching user.

        ``Err(AppError)``
            - ``AppError.NOT_FOUND`` — no user with this email.
            - ``AppError.UNAVAILABLE`` — transient storage failure.
        """
        ...

    async def get_by_id(self, user_id: UserId) -> Result[User, AppError]:
        """Fetch a single ``User`` aggregate by its strong identity.

        Parameters
        ----------
        ──────────
        user_id
            The canonical domain identifier for the requested user.

        Returns
        -------
        ───────
        ``Ok(User)``
            The fully-hydrated aggregate as stored.

        ``Err(AppError)``
            - ``AppError.NOT_FOUND``   — no user with this ID exists.
            - ``AppError.UNAVAILABLE`` — transient storage failure; caller
              may retry.
            - ``AppError.INTERNAL``    — unexpected, non-retryable failure.

        Notes
        -----
        ─────
        Adapters MUST return the complete aggregate including any embedded
        value objects.  Partial hydration must not be observable at this
        boundary.

        """
        ...

    async def get_user_preferences(
        self,
        user_id: UserId,
    ) -> Result[UserProfile, AppError]:
        """Fetch the preference profile for a given user.  [Fix C-A10].

        Returns the full ``UserProfile`` domain entity rather than a raw
        ``dict`` so that callers benefit from static typing, domain
        invariants, and a stable contract that evolves with the domain
        model.

        Parameters
        ----------
        ──────────
        user_id
            The canonical domain identifier of the user whose preferences are
            requested.

        Returns
        -------
        ───────
        ``Ok(UserProfile)``
            The stored preference profile for this user, hydrated as a
            domain entity.

        ``Err(AppError)``
            - ``AppError.NOT_FOUND``   — the user exists but has no stored
              preference profile.  Adapters that return a default profile on
              first access MUST document this behaviour explicitly.
            - ``AppError.UNAVAILABLE`` — transient storage failure.
            - ``AppError.INTERNAL``    — unexpected, non-retryable failure.

        Usage in use-cases
        ──────────────────
        .. code-block:: python

            result = await user_repo.get_user_preferences(user_id)
            match result:
                case Ok(profile):
                    recommended_genres = profile.preferred_genres
                case Err(err) if err is AppError.NOT_FOUND:
                    recommended_genres = GenreDefaults.POPULAR
                case Err(err):
                    return Err(err)

        """
        ...

    async def get_count(self) -> Result[int, AppError]:
        """Return the total number of registered users.

        This is the unfiltered count of every row in the user store,
        regardless of ban status, activity, or admin role.  It is the primary
        input to Phase 7's ``get_system_stats_use_case`` "total users"
        metric.

        Returns
        -------
        ───────
        ``Ok(int)``
            Non-negative count of all stored users.  ``Ok(0)`` is a valid
            response on a freshly initialised system.

        ``Err(AppError)``
            - ``AppError.UNAVAILABLE`` — transient storage failure.
            - ``AppError.INTERNAL``    — unexpected, non-retryable failure.

        Notes
        -----
        ─────
        Adapters MUST issue a single ``SELECT COUNT(*) FROM users_profiles``
        (or backend-equivalent) call.  Loading entities and counting in
        Python is a contract violation — this method exists precisely to
        avoid that.

        """
        ...

    async def get_banned_count(self) -> Result[int, AppError]:
        """Return the number of users currently in the banned state.

        Drives the "banned users" tile on Phase 7's
        ``get_system_stats_use_case`` admin dashboard.  Active and unbanned
        users are excluded.

        Returns
        -------
        ───────
        ``Ok(int)``
            Non-negative count of users where ``is_banned = TRUE`` (or the
            backend's equivalent flag).  Always satisfies
            ``0 ≤ banned_count ≤ get_count()``.

        ``Err(AppError)``
            - ``AppError.UNAVAILABLE`` — transient storage failure.
            - ``AppError.INTERNAL``    — unexpected, non-retryable failure.

        Notes
        -----
        ─────
        Adapters MUST issue a single filtered count
        (``WHERE is_banned = TRUE``) and SHOULD have a partial index on the
        ban flag for efficient scans.  Returning ``get_count() - active_count``
        as a derived value is acceptable only if both counts are read from
        the same snapshot/transaction; otherwise drift is possible.

        """
        ...

    async def get_by_identity(
        self,
        provider: str,
        provider_identity: str,
    ) -> Result[UserId, AppError]:
        """Resolve a central ``UserId`` from a provider identity.

        BAYAN AUTH MIGRATION — Phase 3
        ──────────────────────────────
        This is the primary lookup used during authentication flows.
        Given a ``TelegramId`` or ``GoogleSub`` (as strings), return the
        corresponding central ``UserId``.

        Parameters
        ----------
        ──────────
        provider:
            Provider name e.g. ``"telegram"``, ``"google"``.
        provider_identity:
            The unique ID on the provider side
            (e.g. ``"123456789"`` for Telegram, ``"google-sub-abc"`` for Google).

        Returns
        -------
        ───────
        ``Ok(UserId)``
            The central UserId linked to this identity.

        ``Err(AppError)``
            - ``AppError.NOT_FOUND``   — no user linked to this identity.
            - ``AppError.UNAVAILABLE`` — transient storage failure.

        Notes
        -----
        ─────
        This method exists on ``UserRepo`` (not ``IdentityRepo``) because
        it returns a ``UserId``, not a ``UserIdentity``.  Use-cases that
        need the full ``UserIdentity`` record call ``IdentityRepo.get_by_provider``.
        """
        ...

    async def get_pending_deletion_users(
        self,
        older_than_days: int = 30,
    ) -> Result[list[User], AppError]:
        """Return all users in ``PENDING_DELETION`` status past the grace period.

        BAYAN AUTH MIGRATION — Phase 10
        ───────────────────────────────
        Used by ``PurgeExpiredAccountsUseCase`` to find accounts whose
        ``deleted_at`` is older than *older_than_days*.

        Parameters
        ----------
        older_than_days:
            Minimum age in days since ``deleted_at``.  Users whose
            ``deleted_at`` is newer than this threshold are not returned.

        Returns
        -------
        ``Ok(list[User])``
            Users whose grace period has elapsed.  Empty list when no
            accounts are due for purging.
        ``Err(AppError)``
            - ``AppError.UNAVAILABLE`` — transient storage failure.
        """
        ...

    async def delete(self, user_id: UserId) -> Result[None, AppError]:
        """Permanently remove a user account from the store.

        BAYAN AUTH MIGRATION — Phase 10
        ───────────────────────────────
        Used by ``PurgeExpiredAccountsUseCase`` to hard-delete accounts
        after the 30-day grace period.

        Parameters
        ----------
        user_id:
            The central user identifier to delete.

        Returns
        -------
        ``Ok(None)``
            The user was deleted (or did not exist — idempotent).
        ``Err(AppError)``
            - ``AppError.UNAVAILABLE`` — transient storage failure.
        """
        ...

    # ── commands ──────────────────────────────────────────────────────────

    async def save(self, user: User) -> Result[None, AppError]:
        """Persist a ``User`` aggregate — create if new, update if existing.

        Upsert semantics are used here (unlike ``BookRepo.add`` / ``update``)
        because user identity is established at the authentication boundary
        before the domain layer is reached.  The use-case never needs to
        distinguish "first save" from "subsequent save" at the repository
        level.

        Parameters
        ----------
        ──────────
        user
            The user aggregate to persist.  The adapter uses ``user.id`` to
            determine whether to INSERT or UPDATE.  All fields including
            embedded value objects and the ``UserProfile`` preference
            snapshot are written.

        Returns
        -------
        ───────
        ``Ok(None)``
            The aggregate was successfully persisted.

        ``Err(AppError)``
            - ``AppError.CONFLICT``     — a uniqueness constraint was
              violated (e.g. another user already holds this email after a
              concurrent registration).
            - ``AppError.INVALID_INPUT``— a required field is absent or
              violates a storage constraint not caught by the domain.
            - ``AppError.UNAVAILABLE``  — transient I/O failure; caller may
              retry with back-off.
            - ``AppError.INTERNAL``     — unexpected, non-retryable failure.

        """
        ...

    async def save_user_preferences(
        self,
        user_id: UserId,
        profile: UserProfile,
    ) -> Result[None, AppError]:
        """Persist the user's preference profile (``user_profiles`` row).

        Parameters
        ----------
        user_id:
            The canonical domain identifier of the user.
        profile:
            The updated ``UserProfile`` domain entity to persist.

        Returns
        -------
        ``Ok(None)``
            The profile was successfully persisted.

        ``Err(AppError)``
            - ``AppError.UNAVAILABLE`` — transient storage failure.
        """
        ...
