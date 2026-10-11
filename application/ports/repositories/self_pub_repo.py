"""Self-publishing submission repository port."""

from __future__ import annotations

from typing import Protocol, runtime_checkable

from domain.entities.self_pub_submission import SelfPubSubmission
from shared.errors import AppError
from shared.ids import UserId
from shared.result import Result


@runtime_checkable
class SelfPubRepo(Protocol):
    async def create(self, submission: SelfPubSubmission) -> Result[SelfPubSubmission, AppError]: ...

    async def get_by_id(self, submission_id: str) -> Result[SelfPubSubmission, AppError]: ...

    async def list_by_user(
        self,
        user_id: UserId,
        *,
        limit: int = 50,
        offset: int = 0,
    ) -> Result[list[SelfPubSubmission], AppError]: ...

    async def list_pending(
        self,
        *,
        limit: int = 50,
        offset: int = 0,
    ) -> Result[list[SelfPubSubmission], AppError]: ...

    async def update(self, submission: SelfPubSubmission) -> Result[SelfPubSubmission, AppError]: ...
