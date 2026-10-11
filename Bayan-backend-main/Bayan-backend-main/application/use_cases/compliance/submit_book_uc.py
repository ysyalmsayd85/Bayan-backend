"""Submit book use case — author upload (Phase 7.2)."""

from __future__ import annotations

import uuid
from dataclasses import dataclass

from application.ports.repositories.self_pub_repo import SelfPubRepo
from domain.entities.self_pub_submission import SelfPubSubmission
from shared.errors import AppError
from shared.ids import UserId
from shared.result import Err, Ok, Result


@dataclass(frozen=True)
class SubmitBookInput:
    user_id: UserId
    title: str
    author: str
    description: str = ""
    tags: str = ""
    category_id: int | None = None
    file_url: str = ""
    file_size_mb: float = 0.0
    license_type: str = ""
    license_url: str | None = None


@dataclass(frozen=True)
class SubmitBookOutput:
    submission: SelfPubSubmission


class SubmitBookUseCase:
    def __init__(self, self_pub_repo: SelfPubRepo) -> None:
        self._repo = self_pub_repo

    async def __call__(self, input_dto: SubmitBookInput) -> Result[SubmitBookOutput, AppError]:
        if not input_dto.title or not input_dto.author:
            return Err(AppError.INVALID_INPUT)
        if not input_dto.file_url:
            return Err(AppError.INVALID_INPUT)
        if not input_dto.license_type:
            return Err(AppError.INVALID_INPUT)

        submission = SelfPubSubmission(
            id=uuid.uuid4().hex,
            user_id=str(input_dto.user_id),
            title=input_dto.title,
            author=input_dto.author,
            description=input_dto.description,
            tags=input_dto.tags,
            category_id=input_dto.category_id,
            file_url=input_dto.file_url,
            file_size_mb=input_dto.file_size_mb,
            license_type=input_dto.license_type,
            license_url=input_dto.license_url,
        )
        result = await self._repo.create(submission)
        if result.is_err():
            return Err(result.unwrap_err())
        return Ok(SubmitBookOutput(submission=result.unwrap()))
