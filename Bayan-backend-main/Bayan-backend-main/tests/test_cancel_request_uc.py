"""Tests for application/use_cases/cancel_request_use_case.py."""

from __future__ import annotations

from unittest.mock import AsyncMock

import pytest

from application.use_cases.cancel_request_use_case import (
    CancelRequestInput,
    CancelRequestUseCase,
)
from domain.entities.book_request import RequestStatus
from shared.ids import RequestId, UserId
from shared.result import Err, Ok


@pytest.fixture
def request_repo() -> AsyncMock:
    return AsyncMock()


@pytest.fixture
def use_case(request_repo: AsyncMock) -> CancelRequestUseCase:
    return CancelRequestUseCase(request_repo)


class TestCancelRequest:
    async def test_cancel_pending_request(self, use_case: CancelRequestUseCase, request_repo: AsyncMock) -> None:
        from domain.entities.book_request import BookRequest

        req = BookRequest(
            tenant_id="t1",
            id=RequestId("r1"),
            user_id=UserId("u1"),
            book_id=None,
            status=RequestStatus.PENDING,
        )
        request_repo.get_by_id.return_value = Ok(req)
        request_repo.delete.return_value = Ok(None)

        input_dto = CancelRequestInput(request_id=RequestId("r1"), user_id=UserId("u1"))
        result = await use_case(input_dto)
        assert result.is_ok()
        assert result.unwrap().deleted is True

    async def test_reject_non_pending(self, use_case: CancelRequestUseCase, request_repo: AsyncMock) -> None:
        from domain.entities.book_request import BookRequest

        req = BookRequest(
            tenant_id="t1",
            id=RequestId("r1"),
            user_id=UserId("u1"),
            book_id=None,
            status=RequestStatus.FULFILLED,
        )
        request_repo.get_by_id.return_value = Ok(req)

        input_dto = CancelRequestInput(request_id=RequestId("r1"), user_id=UserId("u1"))
        result = await use_case(input_dto)
        assert result.is_err()

    async def test_ownership_check_fails(self, use_case: CancelRequestUseCase, request_repo: AsyncMock) -> None:
        from domain.entities.book_request import BookRequest

        req = BookRequest(
            tenant_id="t1",
            id=RequestId("r1"),
            user_id=UserId("other"),
            book_id=None,
            status=RequestStatus.PENDING,
        )
        request_repo.get_by_id.return_value = Ok(req)

        input_dto = CancelRequestInput(request_id=RequestId("r1"), user_id=UserId("u1"))
        result = await use_case(input_dto)
        assert result.is_err()

    async def test_not_found_returns_deleted_false(
        self, use_case: CancelRequestUseCase, request_repo: AsyncMock
    ) -> None:
        request_repo.get_by_id.return_value = Err(AppError.NOT_FOUND)

        input_dto = CancelRequestInput(request_id=RequestId("r1"), user_id=UserId("u1"))
        result = await use_case(input_dto)
        assert result.is_ok()
        assert result.unwrap().deleted is False

    async def test_repo_error_propagated(self, use_case: CancelRequestUseCase, request_repo: AsyncMock) -> None:
        request_repo.get_by_id.return_value = Err(AppError.UNAVAILABLE)

        input_dto = CancelRequestInput(request_id=RequestId("r1"), user_id=UserId("u1"))
        result = await use_case(input_dto)
        assert result.is_err()

    async def test_delete_failure_propagated(self, use_case: CancelRequestUseCase, request_repo: AsyncMock) -> None:
        from domain.entities.book_request import BookRequest

        req = BookRequest(
            tenant_id="t1",
            id=RequestId("r1"),
            user_id=UserId("u1"),
            book_id=None,
            status=RequestStatus.PENDING,
        )
        request_repo.get_by_id.return_value = Ok(req)
        request_repo.delete.return_value = Err(AppError.UNAVAILABLE)

        input_dto = CancelRequestInput(request_id=RequestId("r1"), user_id=UserId("u1"))
        result = await use_case(input_dto)
        assert result.is_err()


from shared.errors import AppError
