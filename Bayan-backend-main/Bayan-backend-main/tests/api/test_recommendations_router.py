"""Tests for presentation/api/routers/recommendations_router.py (F5)."""

from __future__ import annotations

from unittest.mock import AsyncMock

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient

from application.dto.discover_dto import CoverColor, DiscoverBookItem
from application.use_cases.recommendations.recommend_books_uc import (
    RecommendationsOutput,
    RecommendBooksUseCase,
)
from presentation.api.auth_deps import get_optional_user
from presentation.api.deps_core import get_recommend_books_uc
from presentation.api.routers.recommendations_router import router
from shared.errors import AppError
from shared.ids import BookId, UserId
from shared.result import Err, Ok

TEST_USER = UserId(42)


def _card(bid: int, title: str, category: str = "أدب") -> DiscoverBookItem:
    return DiscoverBookItem(
        id=BookId(bid),
        title=title,
        author="Author",
        category=category,
        views=10,
        cover_color=CoverColor(from_="#667eea", to="#764ba2"),
    )


@pytest.fixture
def mock_uc() -> AsyncMock:
    return AsyncMock(spec=RecommendBooksUseCase)


@pytest.fixture
def app(mock_uc: AsyncMock) -> FastAPI:
    app = FastAPI()
    app.include_router(router)

    async def _override_uc() -> AsyncMock:
        return mock_uc

    app.dependency_overrides[get_recommend_books_uc] = _override_uc
    app.dependency_overrides[get_optional_user] = lambda: TEST_USER
    return app


@pytest.fixture
def client(app: FastAPI) -> TestClient:
    return TestClient(app)


class TestRecommendations:
    def test_returns_recommended_books(self, client: TestClient, mock_uc: AsyncMock) -> None:
        mock_uc.return_value = Ok(RecommendationsOutput(recommended=[_card(1, "العطر"), _card(2, "اللص")]))

        resp = client.get("/recommendations")

        assert resp.status_code == 200
        payload = resp.json()
        assert payload["recommended"][0]["id"] == 1
        assert payload["recommended"][0]["title"] == "العطر"
        assert payload["recommended"][1]["id"] == 2
        assert payload["recommended"][0]["category"] == "أدب"

    def test_limit_is_passed_through(self, client: TestClient, mock_uc: AsyncMock) -> None:
        mock_uc.return_value = Ok(RecommendationsOutput(recommended=[]))

        resp = client.get("/recommendations?limit=5")

        assert resp.status_code == 200
        assert mock_uc.await_count == 1
        input_dto = mock_uc.await_args.args[0]
        assert input_dto.limit == 5

    def test_anonymous_callers_get_popularity_fallback(self, mock_uc: AsyncMock, app: FastAPI) -> None:
        app.dependency_overrides[get_optional_user] = lambda: None
        mock_uc.return_value = Ok(RecommendationsOutput(recommended=[_card(1, "العطر")]))

        client = TestClient(app)
        resp = client.get("/recommendations")

        assert resp.status_code == 200
        assert len(resp.json()["recommended"]) == 1
        assert mock_uc.await_args.args[0].user_id is None

    def test_uc_error_returns_500(self, client: TestClient, mock_uc: AsyncMock) -> None:
        mock_uc.return_value = Err(AppError.INTERNAL)

        resp = client.get("/recommendations")

        assert resp.status_code == 500
