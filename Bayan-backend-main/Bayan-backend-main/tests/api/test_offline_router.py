"""Tests for the F4 offline download + sync router."""

from __future__ import annotations

from datetime import UTC, datetime
from unittest.mock import AsyncMock

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient

from application.use_cases.offline.download_book_uc import DownloadBookOutput, DownloadBookUseCase
from application.use_cases.offline.list_downloads_uc import ListDownloadsOutput, ListDownloadsUseCase, OfflineBookItem
from application.use_cases.offline.remove_download_uc import RemoveDownloadUseCase
from application.use_cases.offline.toggle_open_uc import MarkOpenedUseCase
from domain.entities.offline_download import DOWNLOAD_STATUS_ACTIVE, OfflineDownload
from presentation.api.auth_deps import get_current_user
from presentation.api.dependencies import get_container
from presentation.api.routers.offline_router import (
    get_download_book_uc,
    get_list_downloads_uc,
    get_mark_opened_uc,
    get_remove_download_uc,
    router,
)
from shared.ids import UserId
from shared.result import Err, Ok

TEST_USER_ID = UserId("test-user-id")
_NOW = datetime(2026, 9, 1, 12, 0, 0, tzinfo=UTC)


@pytest.fixture
def mock_download_uc() -> AsyncMock:
    return AsyncMock(spec=DownloadBookUseCase)


@pytest.fixture
def mock_list_uc() -> AsyncMock:
    return AsyncMock(spec=ListDownloadsUseCase)


@pytest.fixture
def mock_remove_uc() -> AsyncMock:
    return AsyncMock(spec=RemoveDownloadUseCase)


@pytest.fixture
def mock_mark_opened_uc() -> AsyncMock:
    return AsyncMock(spec=MarkOpenedUseCase)


@pytest.fixture
def app(
    mock_download_uc: AsyncMock,
    mock_list_uc: AsyncMock,
    mock_remove_uc: AsyncMock,
    mock_mark_opened_uc: AsyncMock,
) -> FastAPI:
    app = FastAPI()
    app.include_router(router)

    async def _get_user() -> UserId:
        return TEST_USER_ID

    app.dependency_overrides[get_current_user] = _get_user
    app.dependency_overrides[get_download_book_uc] = lambda: mock_download_uc
    app.dependency_overrides[get_list_downloads_uc] = lambda: mock_list_uc
    app.dependency_overrides[get_remove_download_uc] = lambda: mock_remove_uc
    app.dependency_overrides[get_mark_opened_uc] = lambda: mock_mark_opened_uc

    class _FakeContainer:
        def resolve(self, cls: type) -> object:
            raise ValueError(f"Unexpected dependency: {cls}")

    app.dependency_overrides[get_container] = lambda: _FakeContainer()
    return app


@pytest.fixture
def client(app: FastAPI) -> TestClient:
    return TestClient(app)


def _offline_download(book_id: int) -> OfflineDownload:
    return OfflineDownload(
        id=100 + book_id,
        user_id=TEST_USER_ID,
        book_id=book_id,
        device_id="phone-1",
        status=DOWNLOAD_STATUS_ACTIVE,
        file_url="https://r2.example/b.pdf",
        book_hash=f"hash-{book_id}",
        file_size_bytes=1572864,
        downloaded_at=_NOW,
        updated_at=_NOW,
    )


class TestListDownloads:
    def test_lists_downloads(self, client: TestClient, mock_list_uc: AsyncMock) -> None:
        mock_list_uc.return_value = Ok(
            ListDownloadsOutput(
                items=[
                    OfflineBookItem(
                        download=_offline_download(5),
                        title="كتاب الاختبار",
                        author="المؤلف",
                        cover_url="https://r2.example/cover.jpg",
                        file_size_mb=1.5,
                    )
                ]
            )
        )

        resp = client.get("/offline/downloads")

        assert resp.status_code == 200
        data = resp.json()
        assert data["total"] == 1
        assert data["downloads"][0]["id"] == 5
        assert data["downloads"][0]["title"] == "كتاب الاختبار"

    def test_filters_by_device(self, client: TestClient, mock_list_uc: AsyncMock) -> None:
        mock_list_uc.return_value = Ok(ListDownloadsOutput(items=[]))

        resp = client.get("/offline/downloads", params={"device_id": "phone-1"})

        assert resp.status_code == 200
        assert mock_list_uc.await_args.args[0].device_id == "phone-1"


class TestDownloadOffline:
    def test_downloads_book(self, client: TestClient, mock_download_uc: AsyncMock) -> None:
        mock_download_uc.return_value = Ok(
            DownloadBookOutput(
                book_id=5,
                title="كتاب",
                author="مؤلف",
                cover_url=None,
                book_hash="h5",
                file_size_mb=2.0,
                status=DOWNLOAD_STATUS_ACTIVE,
                downloaded_at=_NOW,
                download_token="signed-token",
                expires_in=300,
            )
        )

        resp = client.post("/offline/downloads/5", json={"device_id": "phone-1"})

        assert resp.status_code == 201
        data = resp.json()
        assert data["book_id"] == 5
        # R12: the emitted URL carries NO token in the query string — the
        # signed token is returned separately for the X-Download-Token header.
        assert data["download_url"] == "http://testserver/books/5/download-file"
        assert "?" not in data["download_url"]
        assert data["download_token"] == "signed-token"

    def test_missing_book_404(
        self, client: TestClient, mock_download_uc: AsyncMock, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        from shared.errors import AppError

        mock_download_uc.return_value = Err(AppError.NOT_FOUND)

        resp = client.post("/offline/downloads/5", json={"device_id": "phone-1"})

        assert resp.status_code == 404

    def test_invalid_device_id_422(self, client: TestClient) -> None:
        resp = client.post("/offline/downloads/5", json={"device_id": ""})

        assert resp.status_code == 422


class TestRemoveDownload:
    def test_removes(self, client: TestClient, mock_remove_uc: AsyncMock) -> None:
        mock_remove_uc.return_value = Ok(None)

        resp = client.delete("/offline/downloads/5", params={"device_id": "phone-1"})

        assert resp.status_code == 200
        assert resp.json() == {"ok": True}


class TestMarkOpened:
    def test_marks_opened(self, client: TestClient, mock_mark_opened_uc: AsyncMock) -> None:
        mock_mark_opened_uc.return_value = Ok(None)

        resp = client.post("/offline/downloads/5/open", json={"device_id": "phone-1"})

        assert resp.status_code == 200
        assert resp.json() == {"ok": True}
