"""List pending submissions use case — admin moderation queue (Phase 7.2)."""

from __future__ import annotations

from dataclasses import dataclass

from application.ports.repositories.self_pub_repo import SelfPubRepo
from domain.entities.self_pub_submission import SelfPubSubmission
from shared.errors import AppError
from shared.result import Err, Ok, Result


@dataclass(frozen=True)
class ListPendingSubmissionsInput:
    limit: int = 50
    offset: int = 0


@dataclass(frozen=True)
class ListPendingSubmissionsOutput:
    submissions: list[SelfPubSubmission]


class ListPendingSubmissionsUseCase:
    def __init__(self, self_pub_repo: SelfPubRepo) -> None:
        self._repo = self_pub_repo

    async def __call__(self, input_dto: ListPendingSubmissionsInput) -> Result[ListPendingSubmissionsOutput, AppError]:
        result = await self._repo.list_pending(limit=input_dto.limit, offset=input_dto.offset)
        if result.is_err():
            return Err(result.unwrap_err())
        return Ok(ListPendingSubmissionsOutput(submissions=result.unwrap()))
