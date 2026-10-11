"""Tests for GET /books/{id}/content (R1: registered route + range contract)."""

from __future__ import annotations

from unittest.mock import AsyncMock

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient

from application.use_cases.reader.get_book_content_use_case import (
    ChapterOut,
    GetBookContentOutput,
    GetBookContentUseCase,
    ParagraphOut,
)
from presentation.api.auth_deps import get_current_user
from presentation.api.dependencies import get_container
from presentation.api.routers.reader_router import get_book_content_uc, router
from shared.errors import AppError
from shared.ids import UserId
from shared.result import Err, Ok

TEST_USER_ID = UserId("test-user-id")

GOOD_CONTENT = GetBookContentOutput(
    paragraphs=[
        ParagraphOut(index=0, text="hello", page=1),
        ParagraphOut(index=1, text="world", page=1),
        ParagraphOut(index=2, text="!", page=2),
    ],
    total_paragraphs=3,
    chapters=[ChapterOut(title="Ch1", start_index=0)],
)


@pytest.fixture
def mock_book_content_uc() -> AsyncMock:
    return AsyncMock(spec=GetBookContentUseCase)


@pytest.fixture
def app(mock_book_content_uc: AsyncMock) -> FastAPI:
    app = FastAPI()
    app.include_router(router)

    async def _get_user() -> UserId:
        return TEST_USER_ID

    app.dependency_overrides[get_current_user] = _get_user
    app.dependency_overrides[get_book_content_uc] = lambda: mock_book_content_uc

    class _FakeContainer:
        def resolve(self, cls: type) -> object:
            raise ValueError(f"Unexpected dependency: {cls}")

    app.dependency_overrides[get_container] = lambda: _FakeContainer()
    return app


@pytest.fixture
def client(app: FastAPI) -> TestClient:
    return TestClient(app)


class TestReaderContent:
    def test_route_is_registered(self) -> None:
        paths = {route.path: route.methods for route in router.routes}
        assert "/books/{book_id}/content" in paths
        assert "GET" in paths["/books/{book_id}/content"]

    def test_get_content_ready(self, client: TestClient, mock_book_content_uc: AsyncMock) -> None:
        mock_book_content_uc.return_value = Ok(GOOD_CONTENT)

        resp = client.get("/books/42/content")

        assert resp.status_code == 200
        data = resp.json()
        assert data["status"] == "ready"
        assert data["book_id"] == 42
        assert data["total_paragraphs"] == 3
        assert data["paragraphs"][0] == {"index": 0, "text": "hello", "page": 1}
        assert data["chapters"] == [{"title": "Ch1", "start_index": 0}]

    def test_get_content_range_passes_params(self, client: TestClient, mock_book_content_uc: AsyncMock) -> None:
        mock_book_content_uc.return_value = Ok(
            GetBookContentOutput(
                paragraphs=[ParagraphOut(index=1, text="world", page=1)],
                total_paragraphs=3,
                chapters=[],
            )
        )

        resp = client.get("/books/42/content", params={"from": 1, "to": 1})

        assert resp.status_code == 200
        data = resp.json()
        assert [p["index"] for p in data["paragraphs"]] == [1]
        from_index = mock_book_content_uc.call_args.args[0].from_index
        to_index = mock_book_content_uc.call_args.args[0].to_index
        assert from_index == 1
        assert to_index == 1

    def test_get_content_from_gt_to_returns_400(self, client: TestClient) -> None:
        resp = client.get("/books/42/content", params={"from": 5, "to": 2})

        assert resp.status_code == 400
        assert resp.json()["detail"]["code"] == "INVALID_INPUT"

    def test_get_content_extracting_returns_202(self, client: TestClient, mock_book_content_uc: AsyncMock) -> None:
        mock_book_content_uc.return_value = Ok(None)

        resp = client.get("/books/42/content")

        assert resp.status_code == 202
        assert resp.json() == {"status": "EXTRACTING"}

    def test_get_content_book_not_found_returns_404(self, client: TestClient, mock_book_content_uc: AsyncMock) -> None:
        mock_book_content_uc.return_value = Err(AppError.NOT_FOUND)

        resp = client.get("/books/42/content")

        assert resp.status_code == 404
        assert resp.json()["detail"]["code"] == "NOT_FOUND"
