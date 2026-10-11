"""Use Case: Session management (validate, revoke, list).

BAYAN AUTH MIGRATION — Phase 4
───────────────────────────────
Provides operations for validating session tokens, revoking
individual sessions, and listing active sessions for a user.
"""

from __future__ import annotations

import logging
from dataclasses import dataclass

from application.ports.repositories.session_repo import SessionRepo
from domain.entities.user_session import UserSession
from shared.errors import AppError
from shared.ids import SessionId, UserId
from shared.result import Err, Ok, Result
from shared.time_utils import UtcDatetime

logger = logging.getLogger(__name__)


@dataclass(frozen=True, slots=True, kw_only=True)
class ValidateSessionInput:
    """Parameters for validating a session.

    session_id:
        The session ID to validate.
    """

    session_id: SessionId


@dataclass(frozen=True, slots=True, kw_only=True)
class ValidateSessionOutput:
    """Session validation result.

    session:
        The validated UserSession entity.
    user_id:
        The central UserId that owns the session.
    """

    session: UserSession
    user_id: UserId


@dataclass(frozen=True, slots=True, kw_only=True)
class RevokeSessionInput:
    """Parameters for revoking a session.

    session_id:
        The session ID to revoke.
    """

    session_id: SessionId


@dataclass(frozen=True, slots=True, kw_only=True)
class SessionInfo:
    """Lightweight session information for listing.

    session_id:
        The session ID.
    issued_at:
        When the session was created.
    expires_at:
        When the session expires.
    ip_address:
        Client IP at creation time (if available).
    user_agent:
        Client user-agent string (if available).
    """

    session_id: SessionId
    issued_at: UtcDatetime
    expires_at: UtcDatetime
    ip_address: str | None
    user_agent: str | None = None


class ManageSessionUseCase:
    """Session management operations.

    Provides three operations via separate methods:
    ``validate()``, ``revoke()``, ``list_active()``.
    """

    def __init__(self, session_repo: SessionRepo) -> None:
        self._session_repo = session_repo

    async def validate(
        self,
        input_dto: ValidateSessionInput,
    ) -> Result[ValidateSessionOutput, AppError]:
        """Validate a session by its ID.

        Returns the session and owning user_id if the session is
        active (not revoked, not expired).
        """
        result = await self._session_repo.get_by_id(input_dto.session_id)
        match result:
            case Ok(session):
                if session.is_revoked:
                    return Err(AppError.TOKEN_INVALID)
                if session.is_expired:
                    return Err(AppError.TOKEN_EXPIRED)
                return Ok(
                    ValidateSessionOutput(
                        session=session,
                        user_id=session.user_id,
                    )
                )
            case Err(err):
                return Err(err)
        return Err(AppError.INTERNAL)

    async def revoke(
        self,
        input_dto: RevokeSessionInput,
    ) -> Result[None, AppError]:
        """Revoke a single session by its ID."""
        result = await self._session_repo.get_by_id(input_dto.session_id)
        match result:
            case Ok(session):
                revoked = session.revoke()
                save_result = await self._session_repo.save(revoked)
                if save_result.is_err():
                    return Err(save_result.error)
                return Ok(None)
            case Err(err):
                return Err(err)
        return Err(AppError.INTERNAL)

    async def revoke_all_for_user(
        self,
        user_id: UserId,
    ) -> Result[int, AppError]:
        """Revoke all active sessions for a given user.

        Returns the number of sessions revoked.
        """
        return await self._session_repo.revoke_all_for_user(user_id)

    async def list_active(
        self,
        user_id: UserId,
    ) -> Result[list[SessionInfo], AppError]:
        """List all active (non-revoked, non-expired) sessions for a user."""
        result = await self._session_repo.get_active_by_user_id(user_id)
        match result:
            case Ok(sessions):
                info_list = [
                    SessionInfo(
                        session_id=s.id,
                        issued_at=s.issued_at,
                        expires_at=s.expires_at,
                        ip_address=s.ip_address,
                    )
                    for s in sessions
                ]
                return Ok(info_list)
            case Err(err):
                return Err(err)
        return Err(AppError.INTERNAL)
