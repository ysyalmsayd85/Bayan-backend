from __future__ import annotations

from datetime import datetime

from pydantic import BaseModel, Field, HttpUrl


class PushSubscriptionIn(BaseModel):
    endpoint: str = Field(..., min_length=1, max_length=500)
    p256dh: str = Field(..., min_length=1, max_length=300)
    auth: str = Field(..., min_length=1, max_length=300)


class PushSubscriptionOut(BaseModel):
    endpoint: str
    p256dh: str
    auth: str
    created_at: datetime | str | None = None


class PushUnsubscribeIn(BaseModel):
    endpoint: HttpUrl
