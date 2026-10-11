"""Daily processing queue item — pure domain entity.

domain/entities/daily_queue_item.py
"""

from __future__ import annotations

from dataclasses import dataclass
from enum import StrEnum

from domain.entities.book_request import RequestStatus
from shared.ids import BookId, QueueId, TenantId


class QueueSource(StrEnum):
    """Sources for daily queue items - must match DB CHECK constraint."""

    USER_REQUEST = "user_request"
    DAILY_DISCOVERY = "daily_discovery"
    MANUAL = "manual"
    MASS_IMPORT = "mass_import"
    TELEGRAM_REQUEST = "telegram_request"


@dataclass(frozen=True, slots=True, kw_only=True)
class DailyQueueItem:
    """Immutable queue item for the harvest worker."""

    tenant_id: TenantId
    id: QueueId
    book_id: BookId | None = None
    source: str
    status: RequestStatus
    title: str = ""  # Book title - used by worker for external search
    author: str = ""  # Book author - used by worker for external search
