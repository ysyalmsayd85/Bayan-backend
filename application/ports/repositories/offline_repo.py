"""Offline reading download registry port (F4).

application/ports/repositories/offline_repo.py
──────────────────────────────────────────────
Persists the per-user offline download registry.  ``list_changes_since`` is
the registry side of the sync protocol — it returns every row (active or
removed) whose ``updated_at`` watermark is newer than the client cursor so a
device can reconcile its local offline library.
"""

from __future__ import annotations

from datetime import datetime
from typing import Protocol, runtime_checkable

from domain.entities.offline_download import OfflineDownload
from shared.errors import AppError
from shared.ids import UserId
from shared.result import Result


@runtime_checkable
class OfflineRepo(Protocol):
    async def save(self, download: OfflineDownload) -> Result[OfflineDownload, AppError]: ...

    async def get(self, user_id: UserId, book_id: int, device_id: str) -> Result[OfflineDownload | None, AppError]: ...

    async def list_active(
        self, user_id: UserId, device_id: str | None = None
    ) -> Result[list[OfflineDownload], AppError]: ...

    async def list_changes_since(
        self, user_id: UserId, device_id: str, since: datetime
    ) -> Result[list[OfflineDownload], AppError]: ...

    async def remove(self, user_id: UserId, book_id: int, device_id: str) -> Result[None, AppError]: ...

    async def touch_opened(self, user_id: UserId, book_id: int, device_id: str) -> Result[None, AppError]: ...
