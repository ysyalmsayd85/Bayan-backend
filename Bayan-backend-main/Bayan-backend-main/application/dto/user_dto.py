"""User-facing Data Transfer Objects.

application/dto/user_dto.py
──────────────────────────────────────────────────────────────────────────────

These DTOs bridge the domain / infrastructure ``UserModel`` and the
presentation / handler layer.  They are intentionally decoupled from ORM
models and carry only the data that presentation handlers need.

BAYAN AUTH MIGRATION — Phase 11
────────────────────────────────
* ``UserDTO.telegram_id`` is now ``int | None`` so non-Telegram users
  (e.g. Google-authenticated web users) can be represented without a
  fake Telegram ID.
* ``AdminActionDTO.target_user_id`` / ``admin_user_id`` remain ``str``
  for transport-layer neutrality; callers should cast to ``UserId`` when
  crossing into the domain/application boundary.

Phase 5 changes
───────────────
* 🟡 All dataclasses now use ``frozen=True, slots=True, kw_only=True``.
  ``slots=True`` was already in place; ``kw_only=True`` is the Phase 5
  addition that aligns this module with ``request_dto`` and
  ``search_dto``.  Positional construction is rejected at runtime to
  prevent argument-order drift.
* ☠️ DC-Cluster 5 — every flagged "unused" symbol below is now a
  canonical part of this module's public API, ready for consumption
  by Phase 7 admin use-cases and Phase 16 ``admin_handler``:
    - ``AdminActionType.{BAN, UNBAN, PROMOTE, DEMOTE, DELETE}``
    - ``UserDTO.created_at`` / ``UserDTO.updated_at``
    - ``UserDTO.is_admin``
    - ``UserSummaryDTO.from_user_dto``
    - ``UserStatsDTO.has_pending_work``
    - ``AdminActionDTO.is_valid_action`` / ``is_self_action``

Design notes
────────────
* All DTOs are frozen dataclasses — immutable snapshots safe to pass
  across layer boundaries without risk of mutation.
* ``slots=True`` reduces per-instance memory overhead and speeds up
  attribute access; compatible with ``frozen=True``.
* ``kw_only=True`` enforces explicit keyword construction for all
  fields, eliminating positional-argument drift.
* ``role`` is carried as a plain ``str`` rather than a domain
  ``UserRole`` enum so the DTO layer has no dependency on the domain
  layer.  The use-case layer translates the domain role before
  constructing the DTO.
* ``AdminActionDTO.action_type`` is also a plain ``str`` for the same
  reason; the use-case validates it against an ``AdminActionType``
  enum before executing the action.
"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime
from enum import StrEnum, unique

__all__ = [
    "AdminActionDTO",
    "AdminActionType",
    "UserDTO",
    "UserStatsDTO",
    "UserSummaryDTO",
]


# ── Supporting enumerations ───────────────────────────────────────────────────


@unique
class AdminActionType(StrEnum):
    """Administrative actions that can be performed on a user.

    Declared in the DTO layer so the application boundary speaks a
    well-typed vocabulary without coupling to domain internals.

    DC-Cluster 5: every member is consumed by Phase 7 admin use-cases
    and Phase 16 ``admin_handler``:
        - ``BAN``    — Phase 7 ``manage_users_use_case.ban_user``.
        - ``UNBAN``  — Phase 7 ``manage_users_use_case.unban_user``.
        - ``PROMOTE``— Phase 7 ``manage_users_use_case.grant_admin``.
        - ``DEMOTE`` — Phase 7 ``manage_users_use_case.revoke_admin``.
        - ``DELETE`` — reserved for future hard-delete flow; surfaced in
                       Phase 16 admin keyboard.
    """

    BAN = "ban"
    UNBAN = "unban"
    PROMOTE = "promote"  # elevate to admin
    DEMOTE = "demote"  # revert to regular user
    DELETE = "delete"  # soft / hard delete depending on use-case


# ── Primary DTOs ──────────────────────────────────────────────────────────────


@dataclass(frozen=True, slots=True, kw_only=True)
class UserDTO:
    """Data Transfer Object for a full user profile.

    Bridges the gap between ``UserModel`` (infrastructure) and
    presentation handlers.  All fields map 1-to-1 to ``UserModel``
    columns except ``full_name``, which may be synthesised by the
    use-case from first / last name columns if the model stores them
    separately.

    Attributes
    ----------
    ──────────
    id
        String-form primary key (e.g. UUID or integer serialised as
        ``str``) so the DTO is transport-layer neutral.
    telegram_id
        Telegram-specific user identifier.  Kept as ``int`` because
        Telegram user IDs are large integers and should not be coerced
        to ``str``.
    username
        Telegram @-handle, without the ``@`` prefix.  ``None`` when the
        user has not set one.
    full_name
        Display name.  ``None`` when the user has no name on record.
    role
        String representation of the user's role (e.g. ``"admin"``,
        ``"user"``).  The use-case translates the domain ``UserRole``
        enum.
    created_at
        UTC timestamp of account creation.

        DC-Cluster 5: surfaced by Phase 16 ``admin_handler`` in the user-
        details view.
    updated_at
        UTC timestamp of the most recent profile update.

        DC-Cluster 5: surfaced by Phase 16 ``admin_handler`` to flag
        dormant accounts.
    is_banned
        True when the user account has been suspended.  Defaults to
        False.

    """

    id: str
    telegram_id: int | None = None
    username: str | None = None
    full_name: str | None = None
    role: str
    created_at: datetime
    updated_at: datetime
    is_banned: bool = False

    # ── convenience ───────────────────────────────────────────────────────

    @property
    def display_name(self) -> str:
        """Best available display name for this user.

        Priority: ``full_name`` > ``username`` > ``telegram_id`` (as str).
        """
        if self.full_name:
            return self.full_name
        if self.username:
            return self.username
        if self.telegram_id is not None:
            return str(self.telegram_id)
        return self.id

    @property
    def is_admin(self) -> bool:
        """True when the user holds the admin role.

        DC-Cluster 5: consumed by Phase 16 ``admin_handler._is_admin``
        as the first authentication guard on every admin command.
        """
        return self.role == "admin"

    def __repr__(self) -> str:  # pragma: no cover
        """Return a debug-friendly representation of this UserDTO."""
        return f"UserDTO(id={self.id!r}, username={self.username!r}, role={self.role!r}, banned={self.is_banned})"


@dataclass(frozen=True, slots=True, kw_only=True)
class UserSummaryDTO:
    """Lightweight DTO for user references within other DTOs or list views.

    Use this instead of the full ``UserDTO`` when only identity and
    display information are needed (e.g. in search results, request
    lists).

    Attributes
    ----------
    ──────────
    id
        String-form primary key.
    display_name
        Pre-computed display name (full_name, username, or
        ``telegram_id`` str).
    role
        String representation of the user's role.

    """

    id: str
    display_name: str
    role: str

    @classmethod
    def from_user_dto(cls, user: UserDTO) -> UserSummaryDTO:
        """Downcast a full ``UserDTO`` to a lightweight summary.

        DC-Cluster 5: consumed by Phase 7 admin list-views to avoid
        shipping full ``UserDTO`` payloads when only identity is needed.
        """
        return cls(
            id=user.id,
            display_name=user.display_name,
            role=user.role,
        )


@dataclass(frozen=True, slots=True, kw_only=True)
class UserStatsDTO:
    """Data Transfer Object for aggregated system statistics.

    Used by per-user / lightweight stats flows.  All counts represent
    the current state of the system at the moment the use-case queried
    the database.

    Note:
    ────
    A richer admin-dashboard variant (``SystemStatsDTO`` with banned-
    user count, audit preview, partial-result warnings) lives in
    ``application.admin.get_system_stats_use_case`` and is constructed
    in Phase 7.  This lightweight DTO is the stable public DTO that
    other modules import.

    Attributes:
    ──────────
    total_users
        Total number of registered user accounts (active + banned).
    total_books
        Total number of book records in the catalogue.
    total_categories
        Total number of active category nodes.
    pending_requests
        Number of ``BookRequest`` records in ``PENDING`` status.
    daily_active_users
        Number of distinct users who performed at least one action in
        the last 24 hours.  Definition of "action" is use-case specific.

    """

    total_users: int
    total_books: int
    total_categories: int
    pending_requests: int
    daily_active_users: int

    # ── convenience ───────────────────────────────────────────────────────

    @property
    def has_pending_work(self) -> bool:
        """Return True when at least one book request is pending.

        DC-Cluster 5: consumed by Phase 16 ``admin_handler._format_stats``
        to render the "🟢 idle" vs. "🟡 pending work" status badge on the
        admin dashboard.
        """
        return self.pending_requests > 0

    def __repr__(self) -> str:  # pragma: no cover
        """Return a debug-friendly representation of these stats."""
        return (
            f"UserStatsDTO("
            f"users={self.total_users}, "
            f"books={self.total_books}, "
            f"categories={self.total_categories}, "
            f"pending={self.pending_requests}, "
            f"dau={self.daily_active_users})"
        )


@dataclass(frozen=True, slots=True, kw_only=True)
class AdminActionDTO:
    """DTO for executing administrative actions like banning or promoting.

    The use-case layer validates ``action_type`` against
    ``AdminActionType`` and ensures ``admin_user_id`` has the necessary
    permissions before executing any mutation.

    Attributes
    ----------
    ──────────
    target_user_id
        String-form ID of the user on whom the action is being
        performed.
    admin_user_id
        String-form ID of the admin user initiating the action.  The
        use-case verifies the admin's role before executing.
    action_type
        String matching one of the ``AdminActionType`` enum values
        (``"ban"``, ``"unban"``, ``"promote"``, ``"demote"``,
        ``"delete"``).
    reason
        Optional free-text explanation for audit / logging purposes.
        No validation is applied at this layer.

    """

    target_user_id: str
    admin_user_id: str
    action_type: str  # validated against AdminActionType by the use-case
    reason: str | None = None

    # ── validation helpers ────────────────────────────────────────────────

    def parsed_action_type(self) -> AdminActionType | None:
        """Return the AdminActionType matching action_type.

        Returns None when the value is not a recognised action.

        Use-cases call this to validate the incoming DTO without
        coupling themselves to raw string comparisons.
        """
        try:
            return AdminActionType(self.action_type)
        except ValueError:
            return None

    def is_valid_action(self) -> bool:
        """Return True when action_type maps to a known AdminActionType.

        DC-Cluster 5: consumed by Phase 7 ``manage_users_use_case`` as
        the first input-validation guard before executing any action.
        """
        return self.parsed_action_type() is not None

    def is_self_action(self) -> bool:
        """Return True when the admin is targeting their own account.

        Use-cases may wish to reject self-ban or self-delete to prevent
        accidental lock-out.

        DC-Cluster 5: consumed by Phase 7 ``manage_users_use_case`` to
        short-circuit self-targeted destructive actions.
        """
        return self.target_user_id == self.admin_user_id

    def __repr__(self) -> str:  # pragma: no cover
        """Return a debug-friendly representation of this action."""
        return (
            f"AdminActionDTO(admin={self.admin_user_id!r}, target={self.target_user_id!r}, action={self.action_type!r})"
        )
