"""Router tests for reviews_router.py — pagination of GET /books/{id}/reviews."""

from __future__ import annotations

from datetime import UTC, datetime
from unittest.mock import AsyncMock

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient

from application.use_cases.reviews.get_book_reviews_use_case import (
    GetBookReviewsInput,
    GetBookReviewsOutput,
    GetBookReviewsUseCase,
    ReviewEntry,
)
from presentation.api.routers.reviews_router import get_book_reviews_uc, router
from shared.ids import UserId, mk_user_id
from shared.result import Ok

USER = UserId(mk_user_id())


def _entries(n: int, *, book_id: int = 1) -> list[ReviewEntry]:
    return [
        ReviewEntry(
            id=f"rev-{i}",
            book_id=book_id,
            user_id=str(USER),
            rating=5,
            text="evaluation",
            helpful_count=1,
            created_at=datetime.now(UTC).isoformat(),
        )
        for i in range(n)
    ]


@pytest.fixture
def uc() -> AsyncMock:
    return AsyncMock(spec=GetBookReviewsUseCase)


@pytest.fixture
def app(uc: AsyncMock) -> FastAPI:
    app = FastAPI()
    app.include_router(router)
    app.dependency_overrides[get_book_reviews_uc] = lambda: uc
    return app


@pytest.fixture
def client(app: FastAPI) -> TestClient:
    return TestClient(app)


def _stub_uc(uc: AsyncMock, *, total: int = 0, entries: list[ReviewEntry] | None = None) -> None:
    uc.return_value = Ok(GetBookReviewsOutput(reviews=entries or [], total=total, average_rating=4.2))


class TestListBookReviewsPagination:
    def test_default_page_size(self, client: TestClient, uc: AsyncMock) -> None:
        _stub_uc(uc, total=0, entries=[])
        resp = client.get("/books/1/reviews")
        assert resp.status_code == 200
        assert resp.json() == {"reviews": [], "total": 0, "average_rating": 4.2}
        input_dto = uc.call_args.args[0]
        assert isinstance(input_dto, GetBookReviewsInput)
        assert input_dto.page == 1
        assert input_dto.page_size == 50
        assert input_dto.limit == 50
        assert input_dto.offset == 0

    def test_custom_page_offset(self, client: TestClient, uc: AsyncMock) -> None:
        entries = _entries(20, book_id=7)
        _stub_uc(uc, total=95, entries=entries)
        resp = client.get("/books/7/reviews?page=3&page_size=20")
        assert resp.status_code == 200
        data = resp.json()
        assert data["total"] == 95
        assert len(data["reviews"]) == 20
        assert data["reviews"][0]["id"] == "rev-0"
        assert data["reviews"][0]["book_id"] == 7
        input_dto = uc.call_args.args[0]
        assert input_dto.book_id == 7
        assert input_dto.limit == 20
        assert input_dto.offset == 40

    def test_page_size_over_cap_rejected(self, client: TestClient, uc: AsyncMock) -> None:
        resp = client.get("/books/1/reviews?page_size=1000")
        assert resp.status_code == 422
        uc.assert_not_awaited()

    def test_page_size_zero_rejected(self, client: TestClient, uc: AsyncMock) -> None:
        resp = client.get("/books/1/reviews?page_size=0")
        assert resp.status_code == 422

    def test_page_zero_rejected(self, client: TestClient, uc: AsyncMock) -> None:
        resp = client.get("/books/1/reviews?page=0")
        assert resp.status_code == 422
