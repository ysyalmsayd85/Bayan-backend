"""Use Case: List active sessions for a user.

BAYAN AUTH MIGRATION — Phase 6, Batch 6.C
──────────────────────────────────────────
Returns all active (non-revoked, non-expired) sessions for a given
central UserId.
"""

from __future__ import annotations

import logging
from dataclasses import dataclass

from application.ports.repositories.session_repo import SessionRepo
from shared.errors import AppError
from shared.ids import SessionId, UserId
from shared.result import Err, Ok, Result
from shared.time_utils import UtcDatetime

logger = logging.getLogger(__name__)


@dataclass(frozen=True, slots=True, kw_only=True)
class ListSessionsInput:
    """Parameters for listing sessions.

    user_id:
        The central UserId whose sessions to list.
    """

    user_id: UserId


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
    user_agent: str | None


@dataclass(frozen=True, slots=True, kw_only=True)
class ListSessionsOutput:
    """Active sessions for the user.

    sessions:
        List of active sessions (may be empty).
    """

    sessions: list[SessionInfo]


class ListSessionsUseCase:
    """List all active sessions for a user.

    Flow
    ----
    1. Query ``SessionRepo.get_active_by_user_id(user_id)``.
    2. Map each ``UserSession`` to a lightweight ``SessionInfo`` DTO.
    3. Return the list.
    """

    def __init__(self, session_repo: SessionRepo) -> None:
        self._session_repo = session_repo

    async def __call__(
        self,
        input_dto: ListSessionsInput,
    ) -> Result[ListSessionsOutput, AppError]:
        result = await self._session_repo.get_active_by_user_id(
            input_dto.user_id,
        )
        match result:
            case Ok(sessions):
                info_list = [
                    SessionInfo(
                        session_id=s.id,
                        issued_at=s.issued_at,
                        expires_at=s.expires_at,
                        ip_address=s.ip_address,
                        user_agent=s.user_agent,
                    )
                    for s in sessions
                ]
                return Ok(ListSessionsOutput(sessions=info_list))
            case Err(err):
                return Err(err)
        return Err(AppError.INTERNAL)
