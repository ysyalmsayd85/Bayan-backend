"""Use Case: Get login history for the current user.

Phase 3.5 — GET /users/me/login-history
"""

from __future__ import annotations

from dataclasses import dataclass, field

from application.ports.repositories.login_event_repo import LoginEventRepo
from shared.errors import AppError
from shared.ids import UserId
from shared.result import Err, Ok, Result


@dataclass(frozen=True, slots=True, kw_only=True)
class GetLoginHistoryInput:
    user_id: UserId
    limit: int = 50
    offset: int = 0


@dataclass(frozen=True, slots=True, kw_only=True)
class LoginHistoryEntry:
    id: str
    success: bool
    provider: str
    ip_address: str | None = None
    failure_reason: str | None = None
    attempted_at: str = ""


@dataclass(frozen=True, slots=True, kw_only=True)
class GetLoginHistoryOutput:
    entries: list[LoginHistoryEntry] = field(default_factory=list)


class GetLoginHistoryUseCase:
    """Return recent login events for a user."""

    def __init__(self, login_event_repo: LoginEventRepo) -> None:
        self._login_event_repo = login_event_repo

    async def __call__(
        self,
        input_dto: GetLoginHistoryInput,
    ) -> Result[GetLoginHistoryOutput, AppError]:
        result = await self._login_event_repo.get_by_user_id(
            input_dto.user_id,
            limit=input_dto.limit,
            offset=input_dto.offset,
        )
        if result.is_err():
            return Err(result.unwrap_err())

        events = result.unwrap()
        entries = [
            LoginHistoryEntry(
                id=str(e.id),
                success=e.success,
                provider=e.provider,
                ip_address=e.ip_address,
                failure_reason=e.failure_reason,
                attempted_at=e.attempted_at.isoformat() if e.attempted_at else "",
            )
            for e in events
        ]
        return Ok(GetLoginHistoryOutput(entries=entries))
