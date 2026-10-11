"""Offline reading download boundary models (F4)."""

from __future__ import annotations

from datetime import datetime

from pydantic import BaseModel, Field


class OfflineBookOut(BaseModel):
    """An offline package in a user's library."""

    id: int
    title: str = ""
    author: str = ""
    cover_url: str | None = None
    book_hash: str = ""
    file_size_mb: float = 0.0
    status: str = "active"
    device_id: str = ""
    downloaded_at: datetime | str | None = None
    last_opened_at: datetime | str | None = None
    download_url: str | None = None


class DownloadBookBody(BaseModel):
    device_id: str = Field(..., min_length=1, max_length=128)


class DownloadBookOut(BaseModel):
    """Result of POST /offline/downloads/{book_id}."""

    book_id: int
    title: str = ""
    author: str = ""
    cover_url: str | None = None
    book_hash: str = ""
    file_size_mb: float = 0.0
    status: str = "active"
    downloaded_at: datetime | str | None = None
    download_url: str = ""
    download_token: str = ""
    expires_in: int = 0


class OfflineListOut(BaseModel):
    downloads: list[OfflineBookOut] = Field(default_factory=list)
    total: int = 0


class MarkOpenedBody(BaseModel):
    device_id: str = Field(..., min_length=1, max_length=128)
