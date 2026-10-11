"""Record that a user opened an offline book (F4).

application/use_cases/offline/toggle_open_uc.py
────────────────────────────────────────────────
Refreshes ``last_opened_at`` / ``updated_at`` on the (user, book, device)
registry row so the sync watermark reflects real device activity and other
devices can see the book was recently used.
"""

from __future__ import annotations

from dataclasses import dataclass

from application.ports.repositories.offline_repo import OfflineRepo
from shared.errors import AppError
from shared.ids import UserId
from shared.result import Result


@dataclass(frozen=True)
class MarkOpenedInput:
    user_id: UserId
    book_id: int
    device_id: str


class MarkOpenedUseCase:
    def __init__(self, offline_repo: OfflineRepo) -> None:
        self._offline_repo = offline_repo

    async def __call__(self, input_dto: MarkOpenedInput) -> Result[None, AppError]:
        return await self._offline_repo.touch_opened(input_dto.user_id, input_dto.book_id, input_dto.device_id)
