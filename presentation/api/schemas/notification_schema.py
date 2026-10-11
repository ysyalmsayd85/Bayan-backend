from __future__ import annotations

from datetime import datetime
from typing import Any

from pydantic import BaseModel, Field


class NotificationOut(BaseModel):
    id: str
    type: str
    title: str
    body: str = ""
    is_read: bool = False
    payload: dict[str, Any] = Field(default_factory=dict)
    created_at: datetime | str | None = None


class NotificationListOut(BaseModel):
    notifications: list[NotificationOut] = []
    total: int = 0
    unread: int = 0


class NotificationPreferenceOut(BaseModel):
    type: str
    enabled: bool = True


class NotificationPreferencesOut(BaseModel):
    preferences: list[NotificationPreferenceOut] = []


class UpdateNotificationPreferenceIn(BaseModel):
    type: str
    enabled: bool
