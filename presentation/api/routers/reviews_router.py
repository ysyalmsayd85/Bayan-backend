from __future__ import annotations

import logging

from fastapi import APIRouter, Depends, HTTPException, Query

from application.use_cases.reviews.create_review_use_case import (
    CreateReviewInput,
    CreateReviewUseCase,
)
from application.use_cases.reviews.delete_review_use_case import DeleteReviewInput, DeleteReviewUseCase
from application.use_cases.reviews.get_book_reviews_use_case import (
    GetBookReviewsInput,
    GetBookReviewsUseCase,
)
from application.use_cases.reviews.get_user_reviews_use_case import (
    GetUserReviewsInput,
    GetUserReviewsUseCase,
)
from application.use_cases.reviews.mark_helpful_use_case import MarkHelpfulInput, MarkHelpfulUseCase
from presentation.api.auth_deps import get_current_user
from presentation.api.dependencies import (
    get_container,
    http_error,
    resolve_dep,
)
from presentation.api.schemas.review_schema import (
    ReviewCreate,
    ReviewHelpfulOut,
    ReviewListOut,
    ReviewOut,
)
from shared.ids import UserId

logger = logging.getLogger("bayan.api.reviews")

router = APIRouter(tags=["reviews"])


def get_create_review_uc(container: object = Depends(get_container)) -> CreateReviewUseCase:
    return resolve_dep(container, CreateReviewUseCase, "CreateReviewUseCase")


def get_book_reviews_uc(container: object = Depends(get_container)) -> GetBookReviewsUseCase:
    return resolve_dep(container, GetBookReviewsUseCase, "GetBookReviewsUseCase")


def get_user_reviews_uc(container: object = Depends(get_container)) -> GetUserReviewsUseCase:
    return resolve_dep(container, GetUserReviewsUseCase, "GetUserReviewsUseCase")


def get_mark_helpful_uc(container: object = Depends(get_container)) -> MarkHelpfulUseCase:
    return resolve_dep(container, MarkHelpfulUseCase, "MarkHelpfulUseCase")


def get_delete_review_uc(container: object = Depends(get_container)) -> DeleteReviewUseCase:
    return resolve_dep(container, DeleteReviewUseCase, "DeleteReviewUseCase")


@router.get("/books/{book_id}/reviews", response_model=ReviewListOut)
async def list_book_reviews(
    book_id: int,
    page: int = Query(1, ge=1, description="1-based page number."),
    page_size: int = Query(50, ge=1, le=50, description="Page size, capped at 50."),
    uc: GetBookReviewsUseCase = Depends(get_book_reviews_uc),
) -> ReviewListOut:
    result = await uc(
        GetBookReviewsInput(
            book_id=book_id,
            page=page,
            page_size=page_size,
        )
    )
    if result.is_err():
        raise http_error(result.unwrap_err())
    out = result.unwrap()
    return ReviewListOut(
        reviews=[ReviewOut(**r.__dict__) for r in out.reviews],
        total=out.total,
        average_rating=out.average_rating,
    )


@router.get("/reviews", response_model=ReviewListOut)
async def list_user_reviews(
    user: str | None = Query(None),
    current_user: UserId = Depends(get_current_user),
    uc: GetUserReviewsUseCase = Depends(get_user_reviews_uc),
) -> ReviewListOut:
    if user is None or user == "":
        return ReviewListOut()
    if user != "me":
        raise HTTPException(
            status_code=400,
            detail={"detail": "Invalid user parameter. Only 'me' is supported.", "code": "INVALID_INPUT"},
        )
    result = await uc(GetUserReviewsInput(user_id=current_user))
    if result.is_err():
        raise http_error(result.unwrap_err())
    out = result.unwrap()
    return ReviewListOut(reviews=[ReviewOut(**r.__dict__) for r in out.reviews], total=out.total)


@router.post("/reviews", response_model=ReviewOut, status_code=201)
async def create_review(
    body: ReviewCreate,
    current_user: UserId = Depends(get_current_user),
    uc: CreateReviewUseCase = Depends(get_create_review_uc),
) -> ReviewOut:
    result = await uc(
        CreateReviewInput(
            user_id=current_user,
            book_id=body.book_id,
            rating=body.rating,
            text=body.text,
        )
    )
    if result.is_err():
        raise http_error(result.unwrap_err())
    return ReviewOut(**result.unwrap().__dict__)


@router.post("/reviews/{review_id}/helpful", response_model=ReviewHelpfulOut)
async def mark_helpful(
    review_id: str,
    current_user: UserId = Depends(get_current_user),
    uc: MarkHelpfulUseCase = Depends(get_mark_helpful_uc),
) -> ReviewHelpfulOut:
    result = await uc(MarkHelpfulInput(review_id=review_id, user_id=current_user))
    if result.is_err():
        raise http_error(result.unwrap_err())
    return ReviewHelpfulOut(helpful_count=result.unwrap().helpful_count)


@router.delete("/reviews/{review_id}", status_code=200)
async def delete_review(
    review_id: str,
    current_user: UserId = Depends(get_current_user),
    uc: DeleteReviewUseCase = Depends(get_delete_review_uc),
) -> dict:
    result = await uc(DeleteReviewInput(review_id=review_id, user_id=current_user))
    if result.is_err():
        raise http_error(result.unwrap_err())
    return {}
