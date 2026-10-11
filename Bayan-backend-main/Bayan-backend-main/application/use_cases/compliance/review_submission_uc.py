"""Review submission use case — admin approve/reject (Phase 7.2).

When a submission is approved, a Book record is automatically created
so the book appears in the library with its R2 file_url.
"""

from __future__ import annotations

import logging
from dataclasses import dataclass

from application.ports.repositories.book_repo import BookRepo
from application.ports.repositories.self_pub_repo import SelfPubRepo
from domain.entities.book import Book
from domain.entities.self_pub_submission import SelfPubSubmission
from domain.services.book_hash import generate_book_hash
from shared.constants import DEFAULT_TENANT_ID
from shared.errors import AppError
from shared.ids import BookId
from shared.result import Err, Ok, Result
from shared.tenant_context import TenantContext
from shared.time_utils import utc_now

logger = logging.getLogger(__name__)


@dataclass(frozen=True)
class ReviewSubmissionInput:
    submission_id: str
    reviewed_by: str
    action: str = "approved"
    note: str = ""
    book_id: int | None = None


@dataclass(frozen=True)
class ReviewSubmissionOutput:
    submission: SelfPubSubmission


class ReviewSubmissionUseCase:
    def __init__(
        self,
        self_pub_repo: SelfPubRepo,
        book_repo: BookRepo,
    ) -> None:
        self._repo = self_pub_repo
        self._book_repo = book_repo

    async def __call__(self, input_dto: ReviewSubmissionInput) -> Result[ReviewSubmissionOutput, AppError]:
        result = await self._repo.get_by_id(input_dto.submission_id)
        if result.is_err():
            return Err(result.unwrap_err())

        submission = result.unwrap()
        if submission.status != "pending":
            return Err(AppError.CONFLICT)

        if input_dto.action == "approved":
            book_id = input_dto.book_id
            if book_id is None:
                # Auto-create the Book record so the approved submission appears
                # in the library.  P2-3: resolve a real book id BEFORE calling
                # approve() so no transient book_id=0 is ever produced, and bail
                # out (instead of silently persisting book_id=0) when creation
                # fails or the content is already present.
                book_created = await self._create_book_from_submission(submission)
                if book_created.is_err():
                    err = book_created.unwrap_err()
                    logger.warning(
                        "[ReviewSubmission] Failed to auto-create book for submission=%s: %s",
                        input_dto.submission_id,
                        err.name,
                    )
                    return Err(err)
                book_id = int(book_created.unwrap())
                logger.info(
                    "[ReviewSubmission] Auto-created book_id=%d for submission=%s title=%r",
                    book_id,
                    input_dto.submission_id,
                    submission.title[:60],
                )
            updated = submission.approve(
                reviewed_by=input_dto.reviewed_by,
                book_id=book_id,
                note=input_dto.note,
            )
        elif input_dto.action == "rejected":
            updated = submission.reject(
                reviewed_by=input_dto.reviewed_by,
                note=input_dto.note,
            )
        else:
            return Err(AppError.INVALID_INPUT)

        update_result = await self._repo.update(updated)
        if update_result.is_err():
            return Err(update_result.unwrap_err())
        return Ok(ReviewSubmissionOutput(submission=update_result.unwrap()))

    async def _create_book_from_submission(
        self,
        submission: SelfPubSubmission,
    ) -> Result[BookId, AppError]:
        """Create a Book record from an approved self-published submission.

        P2-3: performs a duplicate pre-check on ``book_hash`` before creating,
        so re-approving content that already exists in the library does not
        produce a second book with the same hash.
        """
        book_hash = generate_book_hash(submission.title, submission.author)

        existing = await self._book_repo.find_by_hash(book_hash)
        if existing.is_err():
            return Err(existing.unwrap_err())
        if existing.unwrap() is not None:
            logger.warning(
                "[ReviewSubmission] Duplicate book for submission=%s title=%r — book with hash %s already exists",
                submission.id,
                submission.title[:60],
                book_hash,
            )
            return Err(AppError.CONFLICT)

        # P2-6: plumb the actor tenant instead of hardcoding the default tenant,
        # so an approved submission is published under the caller's tenant.
        tenant_id = TenantContext.get() or DEFAULT_TENANT_ID

        new_book = Book(
            id=BookId(0),
            tenant_id=tenant_id,
            title=submission.title,
            author=submission.author,
            description=submission.description,
            tags=submission.tags,
            category_id=submission.category_id,
            file_url=submission.file_url or None,
            cover_url=None,
            file_size_mb=submission.file_size_mb,
            book_hash=book_hash,
            license_type=submission.license_type or None,
            license_url=submission.license_url,
            provenance_source="self_published",
            access_type="open",
            submitted_by=submission.user_id,
            views=0,
            downloads=0,
            added_at=utc_now(),
        )
        return await self._book_repo.add(new_book)
