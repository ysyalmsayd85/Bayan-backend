from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any

from application.ports.repositories.audit_repo import AuditRepo
from shared.errors import AppError
from shared.ids import UserId
from shared.result import Ok, Result


@dataclass(frozen=True)
class ActivityEntry:
    id: str
    action: str
    metadata: dict[str, Any] = field(default_factory=dict)
    timestamp: str = ""


@dataclass(frozen=True)
class GetUserActivityInput:
    user_id: UserId
    page: int = 1
    page_size: int = 20


@dataclass(frozen=True)
class GetUserActivityOutput:
    activities: list[ActivityEntry] = field(default_factory=list)
    total: int = 0


class GetUserActivityUseCase:
    def __init__(self, audit_repo: AuditRepo) -> None:
        self._audit_repo = audit_repo

    async def __call__(self, input_dto: GetUserActivityInput) -> Result[GetUserActivityOutput, AppError]:
        import logging

        _logger = logging.getLogger(__name__)
        offset = (input_dto.page - 1) * input_dto.page_size
        try:
            result = await self._audit_repo.get_events_by_actor(
                actor_id=str(input_dto.user_id),
                offset=offset,
                limit=input_dto.page_size,
            )
        except Exception as exc:
            _logger.warning("AuditRepo.get_events_by_actor failed: %s", exc, exc_info=True)
            return Ok(GetUserActivityOutput(activities=[], total=0))

        if result.is_err():
            return Ok(GetUserActivityOutput(activities=[], total=0))

        events, total = result.unwrap()
        activities = [
            ActivityEntry(
                id=str(e.id),
                action=e.action,
                metadata=e.metadata if isinstance(e.metadata, dict) else {},
                timestamp=e.timestamp.isoformat() if hasattr(e.timestamp, "isoformat") else str(e.timestamp),
            )
            for e in events
        ]

        return Ok(
            GetUserActivityOutput(
                activities=activities,
                total=total,
            )
        )
