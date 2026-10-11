"""SessionRepo — outbound repository port for UserSession.

BAYAN AUTH MIGRATION — Phase 3
───────────────────────────────
Manages authenticated user sessions including revocation and expiry.
"""

from __future__ import annotations

from datetime import datetime
from typing import Protocol, runtime_checkable

from domain.entities.user_session import UserSession
from shared.errors import AppError
from shared.ids import SessionId, UserId
from shared.result import Result

__all__ = ["SessionRepo"]


@runtime_checkable
class SessionRepo(Protocol):
    """Outbound port: persistence for ``UserSession`` records."""

    async def get_by_id(
        self,
        session_id: SessionId,
    ) -> Result[UserSession, AppError]:
        """Fetch a single session by its primary key.

        Returns
        -------
        ``Ok(UserSession)``
        ``Err(AppError)``
            - ``AppError.NOT_FOUND``   — no session with this ID.
            - ``AppError.UNAVAILABLE`` — transient storage failure.
        """
        ...

    async def get_active_by_user_id(
        self,
        user_id: UserId,
    ) -> Result[list[UserSession], AppError]:
        """Return all non-revoked, non-expired sessions for a user.

        Returns
        -------
        ``Ok(list[UserSession])``
            Active sessions.  Empty list when none are active.
        ``Err(AppError)``
            - ``AppError.UNAVAILABLE`` — transient storage failure.
        """
        ...

    async def save(
        self,
        session: UserSession,
    ) -> Result[None, AppError]:
        """Persist a ``UserSession`` — insert if new, update if existing.

        Returns
        -------
        ``Ok(None)``
        ``Err(AppError)``
            - ``AppError.UNAVAILABLE`` — transient storage failure.
        """
        ...

    async def rotate_session_token(
        self,
        session_id: SessionId,
        expected_refresh_token_hash: str,
        new_refresh_token_hash: str,
        new_expires_at: datetime,
    ) -> Result[UserSession, AppError]:
        """Atomically rotate a session's refresh-token hash (compare-and-set).

        H-001 (refresh-token race): Persist the rotation with a single
        ``UPDATE ... WHERE refresh_token_hash = :expected`` so that two
        concurrent refreshes using the same token cannot both succeed.  Only
        one caller observes ``Ok``; the loser receives ``Err(CONFLICT)``.

        On success the previous (current) hash is preserved in the stored
        ``current:previous`` format so the stale-token grace window survives
        the rotate.

        Returns
        -------
        ``Ok(UserSession)``
            The updated session (winner of the race).
        ``Err(AppError)``
            - ``AppError.CONFLICT``     — the stored hash no longer equals
              ``expected_refresh_token_hash`` (another refresh won the race).
            - ``AppError.NOT_FOUND``    — no session with this ID.
            - ``AppError.UNAVAILABLE``  — transient storage failure.
        """
        ...

    async def revoke_all_for_user(
        self,
        user_id: UserId,
    ) -> Result[int, AppError]:
        """Revoke all active sessions for a given user.

        Returns
        -------
        ``Ok(int)``
            Number of sessions revoked.
        ``Err(AppError)``
            - ``AppError.UNAVAILABLE`` — transient storage failure.
        """
        ...

    async def delete_expired_sessions(self) -> Result[int, AppError]:
        """Permanently remove all expired (past ``expires_at``) sessions.

        BAYAN AUTH MIGRATION — Phase 10
        ───────────────────────────────
        Used by ``SessionCleanupJob`` to purge stale session records
        and reclaim storage.

        Returns
        -------
        ``Ok(int)``
            Number of deleted rows.
        ``Err(AppError)``
            - ``AppError.UNAVAILABLE`` — transient storage failure.
        """
        ...
