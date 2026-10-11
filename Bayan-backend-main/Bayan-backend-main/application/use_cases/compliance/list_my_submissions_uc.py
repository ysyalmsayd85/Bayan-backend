"""List user's own submissions use case (Phase 7.2)."""

from __future__ import annotations

from dataclasses import dataclass

from application.ports.repositories.self_pub_repo import SelfPubRepo
from domain.entities.self_pub_submission import SelfPubSubmission
from shared.errors import AppError
from shared.ids import UserId
from shared.result import Err, Ok, Result


@dataclass(frozen=True)
class ListMySubmissionsInput:
    user_id: UserId
    limit: int = 50
    offset: int = 0


@dataclass(frozen=True)
class ListMySubmissionsOutput:
    submissions: list[SelfPubSubmission]


class ListMySubmissionsUseCase:
    def __init__(self, self_pub_repo: SelfPubRepo) -> None:
        self._repo = self_pub_repo

    async def __call__(self, input_dto: ListMySubmissionsInput) -> Result[ListMySubmissionsOutput, AppError]:
        result = await self._repo.list_by_user(
            input_dto.user_id,
            limit=input_dto.limit,
            offset=input_dto.offset,
        )
        if result.is_err():
            return Err(result.unwrap_err())
        return Ok(ListMySubmissionsOutput(submissions=result.unwrap()))
