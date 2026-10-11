"""Tests for reading progress + resume endpoints (P1-1)."""

from __future__ import annotations

from unittest.mock import AsyncMock

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient

from application.use_cases.reader.get_reading_progress_use_case import (
    GetReadingProgressOutput,
    GetReadingProgressUseCase,
)
from application.use_cases.reader.upsert_reading_progress_use_case import (
    UpsertReadingProgressOutput,
    UpsertReadingProgressUseCase,
)
from presentation.api.auth_deps import get_current_user
from presentation.api.dependencies import get_container
from presentation.api.routers.reader_router import (
    get_get_reading_progress_uc,
    get_upsert_reading_progress_uc,
    router,
)
from shared.ids import UserId
from shared.result import Ok

TEST_USER_ID = UserId("test-user-id")


@pytest.fixture
def mock_get_reading_progress_uc() -> AsyncMock:
    return AsyncMock(spec=GetReadingProgressUseCase)


@pytest.fixture
def mock_upsert_reading_progress_uc() -> AsyncMock:
    return AsyncMock(spec=UpsertReadingProgressUseCase)


@pytest.fixture
def app(
    mock_get_reading_progress_uc: AsyncMock,
    mock_upsert_reading_progress_uc: AsyncMock,
) -> FastAPI:
    app = FastAPI()
    app.include_router(router)

    async def _get_user() -> UserId:
        return TEST_USER_ID

    app.dependency_overrides[get_current_user] = _get_user
    app.dependency_overrides[get_get_reading_progress_uc] = lambda: mock_get_reading_progress_uc
    app.dependency_overrides[get_upsert_reading_progress_uc] = lambda: mock_upsert_reading_progress_uc

    class _FakeContainer:
        def resolve(self, cls: type) -> object:
            raise ValueError(f"Unexpected dependency: {cls}")

    app.dependency_overrides[get_container] = lambda: _FakeContainer()
    return app


@pytest.fixture
def client(app: FastAPI) -> TestClient:
    return TestClient(app)


class TestReadingProgress:
    def test_get_read_progress_none(self, client: TestClient, mock_get_reading_progress_uc: AsyncMock) -> None:
        mock_get_reading_progress_uc.return_value = Ok(None)

        resp = client.get("/books/42/reading-progress")

        assert resp.status_code == 200
        assert resp.json() is None

    def test_get_read_progress_value(self, client: TestClient, mock_get_reading_progress_uc: AsyncMock) -> None:
        mock_get_reading_progress_uc.return_value = Ok(
            GetReadingProgressOutput(page=128, percent=42.5, updated_at="2026-08-31T00:00:00+00:00")
        )

        resp = client.get("/books/42/reading-progress")

        assert resp.status_code == 200
        data = resp.json()
        assert data["page"] == 128
        assert data["percent"] == 42.5

    def test_upsert_reading_progress(self, client: TestClient, mock_upsert_reading_progress_uc: AsyncMock) -> None:
        mock_upsert_reading_progress_uc.return_value = Ok(
            UpsertReadingProgressOutput(id="rp-1", page=200, percent=66.6, updated_at="2026-08-31T00:00:00+00:00")
        )

        resp = client.put("/books/42/reading-progress", json={"page": 200, "percent": 66.6})

        assert resp.status_code == 200
        data = resp.json()
        assert data["page"] == 200
        assert data["percent"] == 66.6

    def test_upsert_reading_progress_validation(self, client: TestClient) -> None:
        resp = client.put("/books/42/reading-progress", json={"page": 0})

        assert resp.status_code == 422
