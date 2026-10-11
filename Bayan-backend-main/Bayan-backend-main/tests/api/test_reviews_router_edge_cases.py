"""Router edge-case tests for reviews_router.py — create/delete/mark-helpful.

Covers the review endpoints that were previously untested: creating a
review, deleting a review you don't own, and duplicate mark-helpful.
"""

from __future__ import annotations

from datetime import UTC, datetime
from unittest.mock import AsyncMock

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient

from application.use_cases.reviews.create_review_use_case import (
    CreateReviewInput,
    CreateReviewOutput,
    CreateReviewUseCase,
)
from application.use_cases.reviews.delete_review_use_case import (
    DeleteReviewInput,
    DeleteReviewUseCase,
)
from application.use_cases.reviews.get_user_reviews_use_case import (
    GetUserReviewsInput,
    GetUserReviewsOutput,
    UserReviewEntry,
)
from application.use_cases.reviews.mark_helpful_use_case import (
    MarkHelpfulInput,
    MarkHelpfulOutput,
    MarkHelpfulUseCase,
)
from presentation.api.auth_deps import get_current_user
from presentation.api.routers.reviews_router import (
    get_create_review_uc,
    get_delete_review_uc,
    get_mark_helpful_uc,
    get_user_reviews_uc,
    router,
)
from shared.errors import AppError
from shared.ids import UserId, mk_user_id
from shared.result import Err, Ok

USER = UserId(mk_user_id())
OTHER = UserId(mk_user_id())


def _review_out(*, review_id: str = "rev-1", book_id: int = 1, rating: int = 5) -> CreateReviewOutput:
    return CreateReviewOutput(
        id=review_id,
        book_id=book_id,
        rating=rating,
        text="great book",
        helpful_count=1,
        created_at=datetime.now(UTC).isoformat(),
    )


@pytest.fixture
def create_uc() -> AsyncMock:
    return AsyncMock(spec=CreateReviewUseCase)


@pytest.fixture
def delete_uc() -> AsyncMock:
    return AsyncMock(spec=DeleteReviewUseCase)


@pytest.fixture
def helpful_uc() -> AsyncMock:
    return AsyncMock(spec=MarkHelpfulUseCase)


@pytest.fixture
def user_reviews_uc() -> AsyncMock:
    return AsyncMock(spec=None)


@pytest.fixture
def app(
    create_uc: AsyncMock,
    delete_uc: AsyncMock,
    helpful_uc: AsyncMock,
    user_reviews_uc: AsyncMock,
) -> FastAPI:
    app = FastAPI()
    app.include_router(router)
    app.dependency_overrides[get_create_review_uc] = lambda: create_uc
    app.dependency_overrides[get_delete_review_uc] = lambda: delete_uc
    app.dependency_overrides[get_mark_helpful_uc] = lambda: helpful_uc
    app.dependency_overrides[get_user_reviews_uc] = lambda: user_reviews_uc
    app.dependency_overrides[get_current_user] = lambda: USER
    return app


@pytest.fixture
def client(app: FastAPI) -> TestClient:
    return TestClient(app)


class TestCreateReview:
    def test_create_review_201(self, client: TestClient, create_uc: AsyncMock) -> None:
        create_uc.return_value = Ok(_review_out())
        resp = client.post("/reviews", json={"book_id": 1, "rating": 5, "text": "great book"})
        assert resp.status_code == 201
        assert resp.json()["id"] == "rev-1"
        input_dto = create_uc.call_args.args[0]
        assert isinstance(input_dto, CreateReviewInput)
        assert input_dto.user_id == USER
        assert input_dto.book_id == 1
        assert input_dto.rating == 5

    def test_rejects_out_of_range_rating(self, client: TestClient, create_uc: AsyncMock) -> None:
        resp = client.post("/reviews", json={"book_id": 1, "rating": 6})
        assert resp.status_code == 422
        create_uc.assert_not_awaited()

    def test_rejects_missing_book(self, client: TestClient, create_uc: AsyncMock) -> None:
        resp = client.post("/reviews", json={"rating": 4})
        assert resp.status_code == 422


class TestDeleteReview:
    def test_delete_owned_review(self, client: TestClient, delete_uc: AsyncMock) -> None:
        delete_uc.return_value = Ok(None)
        resp = client.delete("/reviews/rev-1")
        assert resp.status_code == 200
        assert resp.json() == {}
        input_dto = delete_uc.call_args.args[0]
        assert isinstance(input_dto, DeleteReviewInput)
        assert input_dto.review_id == "rev-1"
        assert input_dto.user_id == USER

    def test_delete_non_owned_review_forbidden(self, client: TestClient, delete_uc: AsyncMock) -> None:
        delete_uc.return_value = Err(AppError.FORBIDDEN)
        resp = client.delete(f"/reviews/{OTHER}")
        assert resp.status_code == 403

    def test_delete_missing_review_not_found(self, client: TestClient, delete_uc: AsyncMock) -> None:
        delete_uc.return_value = Err(AppError.NOT_FOUND)
        resp = client.delete("/reviews/does-not-exist")
        assert resp.status_code == 404


class TestMarkHelpful:
    def test_mark_helpful(self, client: TestClient, helpful_uc: AsyncMock) -> None:
        helpful_uc.return_value = Ok(MarkHelpfulOutput(helpful_count=3))
        resp = client.post("/reviews/rev-1/helpful")
        assert resp.status_code == 200
        assert resp.json() == {"helpful_count": 3}
        input_dto = helpful_uc.call_args.args[0]
        assert isinstance(input_dto, MarkHelpfulInput)
        assert input_dto.review_id == "rev-1"
        assert input_dto.user_id == USER

    def test_mark_helpful_duplicate_is_conflict(self, client: TestClient, helpful_uc: AsyncMock) -> None:
        helpful_uc.return_value = Err(AppError.CONFLICT)
        resp = client.post("/reviews/rev-1/helpful")
        assert resp.status_code == 409

    def test_mark_helpful_missing_review(self, client: TestClient, helpful_uc: AsyncMock) -> None:
        helpful_uc.return_value = Err(AppError.NOT_FOUND)
        resp = client.post("/reviews/nope/helpful")
        assert resp.status_code == 404


class TestListUserReviews:
    def test_user_me(self, client: TestClient, user_reviews_uc: AsyncMock) -> None:
        user_reviews_uc.return_value = Ok(
            GetUserReviewsOutput(
                reviews=[
                    UserReviewEntry(id="rev-1", book_id=1, rating=5, text="ok", created_at="2026-09-06T00:00:00Z")
                ],
                total=1,
            )
        )
        resp = client.get("/reviews?user=me")
        assert resp.status_code == 200
        data = resp.json()
        assert data["total"] == 1
        assert data["reviews"][0]["id"] == "rev-1"
        input_dto = user_reviews_uc.call_args.args[0]
        assert isinstance(input_dto, GetUserReviewsInput)
        assert input_dto.user_id == USER

    def test_user_other_rejected(self, client: TestClient, user_reviews_uc: AsyncMock) -> None:
        resp = client.get("/reviews?user=someone-else")
        assert resp.status_code == 400
        user_reviews_uc.assert_not_awaited()

    def test_user_empty_returns_empty_list(self, client: TestClient, user_reviews_uc: AsyncMock) -> None:
        resp = client.get("/reviews?user=")
        assert resp.status_code == 200
        assert resp.json() == {"reviews": [], "total": 0, "average_rating": 0.0}
        user_reviews_uc.assert_not_awaited()
