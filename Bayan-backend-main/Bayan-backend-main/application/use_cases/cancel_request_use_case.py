"""Use Case: Cancel a BookRequest (DELETE /requests/{id})."""

from __future__ import annotations

import logging
from dataclasses import dataclass

from application.ports.repositories.book_request_repo import BookRequestRepo
from domain.entities.book_request import RequestStatus
from shared.errors import AppError
from shared.ids import RequestId, UserId
from shared.result import Err, Ok, Result

logger = logging.getLogger(__name__)


@dataclass(frozen=True, slots=True, kw_only=True)
class CancelRequestInput:
    request_id: RequestId
    user_id: UserId


@dataclass(frozen=True, slots=True, kw_only=True)
class CancelRequestOutput:
    deleted: bool


class CancelRequestUseCase:
    """Delete a pending book request.

    Only requests in PENDING status may be deleted.  Any other status
    (QUEUED, PROCESSING, FULFILLED, FAILED) is rejected.
    """

    def __init__(self, request_repo: BookRequestRepo) -> None:
        self._request_repo = request_repo

    async def __call__(self, input_dto: CancelRequestInput) -> Result[CancelRequestOutput, AppError]:
        get_result = await self._request_repo.get_by_id(input_dto.request_id)

        if isinstance(get_result, Err):
            err = get_result.unwrap_err()
            if err is AppError.NOT_FOUND:
                return Ok(CancelRequestOutput(deleted=False))
            return Err(err)

        request = get_result.unwrap()

        if str(request.user_id) != str(input_dto.user_id):
            return Err(AppError.FORBIDDEN)

        if request.status != RequestStatus.PENDING:
            logger.warning(
                "[CancelRequest] request_id=%s status=%s — only PENDING can be cancelled",
                request.id,
                request.status.value,
            )
            return Err(AppError.INVALID_INPUT)

        delete_result = await self._request_repo.delete(input_dto.request_id)

        if isinstance(delete_result, Err):
            return Err(delete_result.unwrap_err())

        return Ok(CancelRequestOutput(deleted=True))
