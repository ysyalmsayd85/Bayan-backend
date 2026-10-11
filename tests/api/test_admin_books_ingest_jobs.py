"""Phase 4 — Contract tests for /admin/books/ingest-jobs endpoints.

Tests
─────
1. GET  /ingest-jobs — list with pagination
2. GET  /ingest-jobs?status=failed — filtered list
3. PUT  /ingest-jobs/{id} — approve needs_review job
4. PUT  /ingest-jobs/{id} — 404 on missing
5. POST /ingest-jobs/{id}/retry — re-queue failed job
6. POST /ingest-jobs/{id}/retry — 400 on published
7. DELETE /ingest-jobs/{id} — delete job without book
8. DELETE /ingest-jobs/{id} — 404 on missing
9. All endpoints require admin auth → 401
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

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient

from application.ports.external.file_storage_port import FileStoragePort
from application.ports.external.jwt_port import JwtPort
from application.ports.repositories.ingestion_job_repo import IngestionJobRepo
from application.use_cases.process_ingestion_jobs_use_case import (
    ProcessIngestionJobsUseCase,
)
from config.settings import get_settings
from presentation.api.routers.admin_books_router import router
from shared.result import Err, Ok


def _make_container() -> MagicMock:
    mock_repo = MagicMock(spec=IngestionJobRepo)
    mock_repo.list_jobs = AsyncMock()
    mock_repo.get_by_id = AsyncMock()
    mock_repo.delete = AsyncMock()
    mock_repo.update_metadata = AsyncMock(return_value=Ok(None))

    mock_file_storage = MagicMock(spec=FileStoragePort)
    mock_file_storage.delete_file = AsyncMock()

    mock_process_uc = MagicMock(spec=ProcessIngestionJobsUseCase)
    mock_process_uc.reprocess_from_review = AsyncMock()
    mock_process_uc.retry_job = AsyncMock()

    def resolve_side_effect(key: type) -> object:
        if key is IngestionJobRepo:
            return mock_repo
        if key is FileStoragePort:
            return mock_file_storage
        if key is ProcessIngestionJobsUseCase:
            return mock_process_uc
        if key is JwtPort:
            return MagicMock()
        raise KeyError(f"Unknown DI key: {key}")

    container = MagicMock()
    container.resolve.side_effect = resolve_side_effect
    return container


@pytest.fixture
def app() -> FastAPI:
    _app = FastAPI()
    _app.include_router(router)
    _app.state.deps = _make_container()
    return _app


@pytest.fixture
def client(app: FastAPI) -> TestClient:
    return TestClient(app)


def _auth_headers() -> dict:
    return {"X-Admin-Key": get_settings().ADMIN_API_KEY}


class TestListIngestionJobs:
    url = "/admin/books/ingest-jobs"

    def test_list_all(self, client: TestClient) -> None:
        repo = client.app.state.deps.resolve(IngestionJobRepo)
        repo.list_jobs.return_value = Ok(
            (
                [
                    {
                        "id": "job_001",
                        "object_key": "books/test.pdf",
                        "original_filename": "test.pdf",
                        "size_bytes": 1024,
                        "status": "needs_review",
                        "extracted_title": "Test",
                        "extracted_author": "Author",
                        "category_id": 5,
                        "classification_confidence": 0.0,
                        "book_id": None,
                        "error_detail": None,
                        "created_at": None,
                        "updated_at": None,
                    },
                ],
                1,
            )
        )

        resp = client.get(self.url, headers=_auth_headers())

        assert resp.status_code == 200
        body = resp.json()
        assert body["total"] == 1
        assert len(body["items"]) == 1
        assert body["items"][0]["status"] == "needs_review"
        repo.list_jobs.assert_called_with(status=None, page=1, page_size=20)

    def test_list_filtered_by_status(self, client: TestClient) -> None:
        repo = client.app.state.deps.resolve(IngestionJobRepo)
        repo.list_jobs.return_value = Ok(([], 0))

        resp = client.get(f"{self.url}?status=failed", headers=_auth_headers())

        assert resp.status_code == 200
        repo.list_jobs.assert_called_with(status="failed", page=1, page_size=20)

    def test_unauthenticated_returns_401(self, client: TestClient) -> None:
        resp = client.get(self.url)
        assert resp.status_code == 401


class TestUpdateIngestionJob:
    url = "/admin/books/ingest-jobs/job_001"

    def test_approve_needs_review(self, client: TestClient) -> None:
        process_uc = client.app.state.deps.resolve(ProcessIngestionJobsUseCase)
        process_uc.reprocess_from_review.return_value = Ok(42)

        resp = client.put(
            self.url,
            json={"title": "New Title", "author": "New Author", "category_id": 3},
            headers=_auth_headers(),
        )

        assert resp.status_code == 200
        body = resp.json()
        assert body["book_id"] == 42
        assert body["status"] == "published"
        process_uc.reprocess_from_review.assert_called_with(
            "job_001",
            title="New Title",
            author="New Author",
            category_id=3,
        )

    def test_not_found_returns_404(self, client: TestClient) -> None:
        process_uc = client.app.state.deps.resolve(ProcessIngestionJobsUseCase)
        process_uc.reprocess_from_review.return_value = Err("Job not found")

        resp = client.put(self.url, json={}, headers=_auth_headers())
        assert resp.status_code == 404

    def test_unauthenticated_returns_401(self, client: TestClient) -> None:
        resp = client.put(self.url, json={})
        assert resp.status_code == 401


class TestRetryIngestionJob:
    url = "/admin/books/ingest-jobs/job_001/retry"

    def test_retry_failed(self, client: TestClient) -> None:
        process_uc = client.app.state.deps.resolve(ProcessIngestionJobsUseCase)
        process_uc.retry_job.return_value = Ok(None)

        resp = client.post(self.url, headers=_auth_headers())

        assert resp.status_code == 200
        assert resp.json()["status"] == "ok"
        process_uc.retry_job.assert_called_with("job_001")

    def test_retry_non_failed_returns_400(self, client: TestClient) -> None:
        process_uc = client.app.state.deps.resolve(ProcessIngestionJobsUseCase)
        process_uc.retry_job.return_value = Err("Cannot retry job in status 'published'")

        resp = client.post(self.url, headers=_auth_headers())
        assert resp.status_code == 400

    def test_unauthenticated_returns_401(self, client: TestClient) -> None:
        resp = client.post(self.url)
        assert resp.status_code == 401


class TestDeleteIngestionJob:
    url = "/admin/books/ingest-jobs/job_001"

    def test_delete_without_book_also_removes_object(self, client: TestClient) -> None:
        repo = client.app.state.deps.resolve(IngestionJobRepo)
        repo.get_by_id.return_value = Ok(
            {
                "id": "job_001",
                "object_key": "books/orphaned.pdf",
                "book_id": None,
            }
        )
        repo.delete.return_value = Ok(None)

        file_storage = client.app.state.deps.resolve(FileStoragePort)
        file_storage.delete_file.return_value = Ok(None)

        resp = client.delete(self.url, headers=_auth_headers())

        assert resp.status_code == 200
        file_storage.delete_file.assert_called_with("books/orphaned.pdf")
        repo.delete.assert_called_with("job_001")

    def test_delete_with_book_skips_object_removal(self, client: TestClient) -> None:
        repo = client.app.state.deps.resolve(IngestionJobRepo)
        repo.get_by_id.return_value = Ok(
            {
                "id": "job_001",
                "object_key": "books/has_book.pdf",
                "book_id": 42,
            }
        )
        repo.delete.return_value = Ok(None)

        file_storage = client.app.state.deps.resolve(FileStoragePort)
        file_storage.delete_file = AsyncMock()

        resp = client.delete(self.url, headers=_auth_headers())

        assert resp.status_code == 200
        file_storage.delete_file.assert_not_called()
        repo.delete.assert_called_with("job_001")

    def test_not_found_returns_404(self, client: TestClient) -> None:
        repo = client.app.state.deps.resolve(IngestionJobRepo)
        repo.get_by_id.return_value = Ok(None)

        resp = client.delete(self.url, headers=_auth_headers())
        assert resp.status_code == 404

    def test_unauthenticated_returns_401(self, client: TestClient) -> None:
        resp = client.delete(self.url)
        assert resp.status_code == 401
