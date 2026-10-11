"""Remove a book from a device's offline library (F4).

application/use_cases/offline/remove_download_uc.py
────────────────────────────────────────────────────
Soft-deletes the (user, book, device) registry row.  Removal is idempotent —
deleting a book that was never downloaded (or is already removed) succeeds —
because sync clients routinely replay the same delete.
"""

from __future__ import annotations

from dataclasses import dataclass

from application.ports.repositories.offline_repo import OfflineRepo
from shared.errors import AppError
from shared.ids import UserId
from shared.result import Result


@dataclass(frozen=True)
class RemoveDownloadInput:
    user_id: UserId
    book_id: int
    device_id: str


class RemoveDownloadUseCase:
    def __init__(self, offline_repo: OfflineRepo) -> None:
        self._offline_repo = offline_repo

    async def __call__(self, input_dto: RemoveDownloadInput) -> Result[None, AppError]:
        return await self._offline_repo.remove(input_dto.user_id, input_dto.book_id, input_dto.device_id)
