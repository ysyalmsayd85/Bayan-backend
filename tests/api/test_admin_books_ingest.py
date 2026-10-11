"""Phase 2 — Contract tests for POST /admin/books/ingest.

Tests
─────
1. Request with 2 valid + 1 nonexistent object_key → 200 with mixed statuses.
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

from unittest.mock import AsyncMock, MagicMock

from fastapi import FastAPI
from fastapi.testclient import TestClient

from application.ports.external.file_storage_port import FileStoragePort
from application.ports.external.jwt_port import JwtPort
from application.ports.repositories.ingestion_job_repo import IngestionJobRepo
from application.use_cases.create_ingestion_jobs_use_case import (
    CreateIngestionJobsOutput,
    CreateIngestionJobsUseCase,
    IngestionJobResult,
)
from application.use_cases.process_archive_job_use_case import (
    ProcessArchiveJobUseCase,
)
from application.use_cases.process_ingestion_jobs_use_case import (
    ProcessIngestionJobsUseCase,
)
from config.settings import get_settings
from presentation.api.routers.admin_books_router import router
from shared.errors import AppError
from shared.result import Err, Ok


def _make_container() -> MagicMock:
    mock_storage = MagicMock(spec=FileStoragePort)
    mock_storage.get_file_size = AsyncMock()
    mock_storage.get_file_size.side_effect = [
        Ok(1_048_576),  # valid.pdf → exists, 1MB
        Ok(2_097_152),  # valid.epub → exists, 2MB
        Err(AppError.NOT_FOUND),  # missing.pdf → not found
    ]

    saved_jobs: list[dict] = []

    async def fake_save_batch(jobs: list[dict]) -> Ok:
        saved_jobs.clear()
        saved_jobs.extend(jobs)
        return Ok(jobs)

    mock_repo = MagicMock(spec=IngestionJobRepo)
    mock_repo.save_batch = AsyncMock(side_effect=fake_save_batch)

    mock_uc = AsyncMock(spec=CreateIngestionJobsUseCase)

    async def fake_execute(input_dto):
        items = []
        for item in input_dto.items:
            result = await mock_storage.get_file_size(item.object_key)
            if result.is_err():
                items.append(
                    IngestionJobResult(
                        id="job_missing_001",
                        object_key=item.object_key,
                        original_filename=item.filename,
                        size_bytes=0,
                        status="failed",
                        error_detail=f"Object not found in storage: {item.object_key}",
                    )
                )
            else:
                items.append(
                    IngestionJobResult(
                        id=f"job_{item.object_key.replace('/', '_')}",
                        object_key=item.object_key,
                        original_filename=item.filename,
                        size_bytes=result.unwrap(),
                        status="pending",
                    )
                )
        return Ok(CreateIngestionJobsOutput(jobs=tuple(items)))

    mock_uc.side_effect = fake_execute

    mock_process_uc = MagicMock(spec=ProcessIngestionJobsUseCase)
    mock_process_uc.drain_pending = AsyncMock(return_value=Ok(0))

    mock_archive_uc = MagicMock(spec=ProcessArchiveJobUseCase)
    mock_archive_uc.drain_pending_archives = AsyncMock(return_value=Ok(0))

    def resolve_side_effect(key: type) -> object:
        if key is CreateIngestionJobsUseCase:
            return mock_uc
        if key is ProcessIngestionJobsUseCase:
            return mock_process_uc
        if key is ProcessArchiveJobUseCase:
            return mock_archive_uc
        if key is JwtPort:
            return MagicMock()
        raise KeyError(f"Unknown DI key: {key}")

    container = MagicMock()
    container.resolve.side_effect = resolve_side_effect
    return container


class TestCreateIngestionJobs:
    """POST /admin/books/ingest contract tests."""

    def test_ingest_mixed_existence(self) -> None:
        """2 valid objects → pending, 1 missing → failed."""
        get_settings.cache_clear()

        _app = FastAPI()
        _app.include_router(router)
        _app.state.deps = _make_container()

        client = TestClient(_app)

        resp = client.post(
            "/admin/books/ingest",
            json={
                "items": [
                    {"object_key": "books/incoming/abc/valid.pdf", "filename": "valid.pdf"},
                    {"object_key": "books/incoming/def/valid.epub", "filename": "valid.epub"},
                    {"object_key": "books/incoming/ghi/missing.pdf", "filename": "missing.pdf"},
                ]
            },
            headers={"X-Admin-Key": get_settings().ADMIN_API_KEY},
        )

        assert resp.status_code == 200
        body = resp.json()
        assert "jobs" in body
        assert len(body["jobs"]) == 3

        statuses = {j["status"] for j in body["jobs"]}
        assert statuses == {"pending", "failed"}

        pending_jobs = [j for j in body["jobs"] if j["status"] == "pending"]
        failed_jobs = [j for j in body["jobs"] if j["status"] == "failed"]
        assert len(pending_jobs) == 2
        assert len(failed_jobs) == 1

        assert failed_jobs[0]["original_filename"] == "missing.pdf"
        assert failed_jobs[0]["error_detail"] is not None
        assert "not found" in failed_jobs[0]["error_detail"].lower()

    def test_unauthenticated_returns_401(self) -> None:
        """Request without admin credentials returns 401."""
        get_settings.cache_clear()

        _app = FastAPI()
        _app.include_router(router)
        _app.state.deps = _make_container()

        client = TestClient(_app)

        resp = client.post(
            "/admin/books/ingest",
            json={
                "items": [
                    {"object_key": "books/incoming/abc/valid.pdf", "filename": "valid.pdf"},
                ]
            },
        )

        assert resp.status_code == 401
