"""Phase 1 — Contract tests for POST /admin/books/upload-urls.

Tests
─────
1. Request 3 URLs (1 invalid extension) → 200 with 2 URLs + 1 error entry.
2. Unauthenticated → 401.
"""

from __future__ import annotations

import os

os.environ.setdefault("BOT_TOKEN", "test_bot_token_12345")
os.environ.setdefault("ADMIN_ID", "42")
os.environ.setdefault("DATABASE_URL", "postgresql+asyncpg://postgres:postgres@localhost:5432/bayan_test")
os.environ.setdefault("GROQ_API_KEY", "gsk_test_key_placeholder")
os.environ.setdefault("AUDIT_HMAC_KEY", "x" * 32)
os.environ.setdefault("ADMIN_API_KEY", "test-admin-key-123")
os.environ.setdefault("BULK_UPLOAD_MAX_FILES", "500")
os.environ.setdefault("BULK_UPLOAD_MAX_SIZE_MB", "200")

from unittest.mock import AsyncMock, MagicMock

from fastapi import FastAPI
from fastapi.testclient import TestClient

from application.use_cases.generate_upload_urls_use_case import (
    GenerateUploadUrlsOutput,
    GenerateUploadUrlsUseCase,
    UploadUrlResultItem,
)
from config.settings import get_settings
from presentation.api.routers.admin_books_router import router
from shared.result import Ok


def _make_container() -> MagicMock:
    mock_uc = AsyncMock(spec=GenerateUploadUrlsUseCase)
    mock_uc.return_value = Ok(
        GenerateUploadUrlsOutput(
            items=(
                UploadUrlResultItem(
                    filename="valid.pdf",
                    object_key="books/incoming/abc/valid.pdf",
                    upload_url="https://r2.example.com/upload/abc",
                ),
                UploadUrlResultItem(
                    filename="invalid.exe",
                    error="Unsupported extension 'exe'. Allowed: djvu, epub, fb2, mobi, pdf",
                ),
                UploadUrlResultItem(
                    filename="another.epub",
                    object_key="books/incoming/def/another.epub",
                    upload_url="https://r2.example.com/upload/def",
                ),
            )
        )
    )
    container = MagicMock()
    container.resolve.return_value = mock_uc
    return container


class TestGenerateUploadUrls:
    """POST /admin/books/upload-urls contract tests."""

    def test_upload_urls_with_invalid_extension(self) -> None:
        """Request 3 URLs where 1 has an invalid extension → 200 with 2 URLs + 1 error."""
        get_settings.cache_clear()

        _app = FastAPI()
        _app.include_router(router)
        _app.state.deps = _make_container()

        client = TestClient(_app)

        resp = client.post(
            "/admin/books/upload-urls",
            json={
                "files": [
                    {"filename": "valid.pdf", "size_bytes": 1000, "content_type": "application/pdf"},
                    {"filename": "invalid.exe", "size_bytes": 500, "content_type": "application/x-msdownload"},
                    {"filename": "another.epub", "size_bytes": 2000, "content_type": "application/epub+zip"},
                ]
            },
            headers={"X-Admin-Key": get_settings().ADMIN_API_KEY},
        )

        assert resp.status_code == 200
        body = resp.json()
        assert "items" in body
        assert len(body["items"]) == 3

        assert body["items"][0]["filename"] == "valid.pdf"
        assert body["items"][0]["upload_url"] is not None
        assert body["items"][0]["object_key"] is not None
        assert body["items"][0]["error"] is None

        assert body["items"][1]["filename"] == "invalid.exe"
        assert body["items"][1]["upload_url"] is None
        assert body["items"][1]["error"] is not None

        assert body["items"][2]["filename"] == "another.epub"
        assert body["items"][2]["upload_url"] is not None
        assert body["items"][2]["object_key"] is not None
        assert body["items"][2]["error"] is None

    def test_unauthenticated_returns_401(self) -> None:
        """Request without admin credentials returns 401."""
        get_settings.cache_clear()

        _app = FastAPI()
        _app.include_router(router)
        _app.state.deps = _make_container()

        client = TestClient(_app)

        resp = client.post(
            "/admin/books/upload-urls",
            json={
                "files": [
                    {"filename": "book.pdf", "size_bytes": 1000, "content_type": "application/pdf"},
                ]
            },
        )

        assert resp.status_code == 401
