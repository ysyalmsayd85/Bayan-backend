"""presentation/api/routers/requests_router.py.

HTTP router for book-request resources (D7, D8, D9).

Endpoints
---------
POST   /requests                     — submit a book request (RequestBookUseCase)
GET    /requests?status=&limit=      — list a user's requests {requests, total}
GET    /requests/{request_id}        — fetch one request by id (ownership check)
DELETE /requests/{request_id}        — cancel a pending request
"""

from __future__ import annotations

import logging

from fastapi import APIRouter, Depends, HTTPException, Query

from application.ports.repositories.book_request_repo import BookRequestRepo
from application.use_cases.cancel_request_use_case import (
    CancelRequestInput,
    CancelRequestUseCase,
)
from application.use_cases.request_book_use_case import RequestBookInput, RequestBookUseCase
from domain.entities.book_request import RequestStatus
from presentation.api.auth import get_current_user
from presentation.api.dependencies import get_container, get_request_use_case, http_error, resolve_dep
from presentation.api.rate_limiter import per_user_request_limiter
from presentation.api.schemas import RequestCreate, RequestOut
from presentation.api.schemas.request import RequestListOut
from shared.ids import BookId, RequestId, UserId
from shared.result import Ok

logger = logging.getLogger("bayan.api.requests")

router = APIRouter(prefix="/requests", tags=["requests"])

_DEFAULT_LIMIT = 50
_MAX_LIMIT = 200


# ── Local dependency: BookRequestRepo (registered in bootstrap DI) ────────


def get_book_request_repo(container: object = Depends(get_container)) -> BookRequestRepo:
    """Resolve the BookRequestRepo from the DI container."""
    return resolve_dep(container, BookRequestRepo, "BookRequestRepo")  # type: ignore[type-abstract]


def get_cancel_request_use_case(
    container: object = Depends(get_container),
) -> CancelRequestUseCase:
    """Resolve the CancelRequestUseCase from the DI container."""
    return resolve_dep(container, CancelRequestUseCase, "CancelRequestUseCase")


def _parse_status(raw: str | None) -> RequestStatus | None:
    """Convert an optional status string into a RequestStatus or 400."""
    if raw is None or raw == "":
        return None
    try:
        return RequestStatus(raw)
    except ValueError as exc:
        valid = ", ".join(s.value for s in RequestStatus)
        raise HTTPException(
            status_code=400,
            detail={"detail": f"Invalid status {raw!r}. Valid values: {valid}.", "code": "INVALID_INPUT"},
        ) from exc


# ── Endpoints ─────────────────────────────────────────────────────────────────


@router.post("", status_code=201, response_model=RequestOut)
async def create_request(
    body: RequestCreate,
    request_uc: RequestBookUseCase = Depends(get_request_use_case),
    current_user: UserId = Depends(get_current_user),
    _rate_limit: None = Depends(per_user_request_limiter),
) -> RequestOut:
    """Submit a request for a not-yet-available book (enqueued for the harvester)."""
    result = await request_uc(
        RequestBookInput(
            user_id=current_user,
            book_id=BookId(body.book_id) if body.book_id is not None else None,
            title=body.title,
            author=body.author,
            notes=body.notes,
        )
    )

    if result.is_err():
        err = result.unwrap_err()
        logger.warning("[API] POST /requests failed: %s", err)
        raise http_error(err)

    output = result.unwrap()
    return RequestOut.from_entity(output.request, is_new=output.is_new)


@router.get("", response_model=RequestListOut)
async def list_requests(
    status: str | None = Query(None, description="Optional status filter."),
    limit: int = Query(_DEFAULT_LIMIT, ge=1, le=_MAX_LIMIT),
    repo: BookRequestRepo = Depends(get_book_request_repo),
    current_user: UserId = Depends(get_current_user),
) -> RequestListOut:
    """List the current authenticated user's requests, newest first."""
    status_filter = _parse_status(status)
    result = await repo.get_by_user(current_user, status=status_filter, limit=limit)
    if result.is_err():
        raise http_error(result.unwrap_err())

    count_result = await repo.count_by_user(current_user, status=status_filter)
    total = count_result.unwrap() if isinstance(count_result, Ok) else 0

    return RequestListOut(
        requests=[RequestOut.from_entity(r) for r in result.unwrap()],
        total=total,
    )


@router.get("/{request_id}", response_model=RequestOut)
async def get_request(
    request_id: str,
    repo: BookRequestRepo = Depends(get_book_request_repo),
    current_user: UserId = Depends(get_current_user),
) -> RequestOut:
    """Fetch a single request by id (ownership verified)."""
    result = await repo.get_by_id(RequestId(request_id))
    if result.is_err():
        raise http_error(result.unwrap_err(), detail=f"Request {request_id} not found.")

    request = result.unwrap()
    if str(request.user_id) != str(current_user):
        raise HTTPException(
            status_code=403,
            detail={"detail": "You do not own this request.", "code": "PERMISSION_DENIED"},
        )

    return RequestOut.from_entity(request)


@router.delete("/{request_id}", status_code=204)
async def delete_request(
    request_id: str,
    cancel_uc: CancelRequestUseCase = Depends(get_cancel_request_use_case),
    current_user: UserId = Depends(get_current_user),
) -> None:
    """Cancel a pending book request (D9)."""
    result = await cancel_uc(
        CancelRequestInput(
            request_id=RequestId(request_id),
            user_id=current_user,
        )
    )

    if result.is_err():
        err = result.unwrap_err()
        logger.warning("[API] DELETE /requests/%s failed: %s", request_id, err)
        raise http_error(err, detail=f"Request {request_id} not found.")
