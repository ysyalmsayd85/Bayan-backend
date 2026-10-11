"""Tests for the compliance ReviewSubmissionUseCase (P2-3).

Covers the correctness fixes: real book_id resolution (no transient
``book_id=0``) and a duplicate pre-check before auto-creating a book.
"""

from __future__ import annotations

from types import SimpleNamespace
from unittest.mock import AsyncMock

from application.use_cases.compliance.review_submission_uc import (
    ReviewSubmissionInput,
    ReviewSubmissionUseCase,
)
from domain.entities.self_pub_submission import SelfPubSubmission
from shared.errors import AppError
from shared.result import Err, Ok
from shared.tenant_context import TenantContext

NOW = SimpleNamespace(isoformat=lambda *_: "2025-01-01T00:00:00+00:00")


def _submission(**overrides: object) -> SelfPubSubmission:
    base: dict[str, object] = dict(
        id="sub-1",
        user_id="u1",
        title="My Book",
        author="Author",
        description="A great book",
        tags="fiction",
        category_id=1,
        file_url="https://example.com/book.pdf",
        file_size_mb=2.5,
        license_type="open",
        license_url=None,
        status="pending",
        created_at=NOW,
    )
    base.update(overrides)
    return SelfPubSubmission(**base)


def _make_use_case() -> ReviewSubmissionUseCase:
    return ReviewSubmissionUseCase(self_pub_repo=AsyncMock(), book_repo=AsyncMock())


class TestReviewSubmissionApproval:
    async def test_success_auto_creates_book_and_uses_real_id(self) -> None:
        uc = _make_use_case()
        uc._repo.get_by_id = AsyncMock(return_value=Ok(_submission()))
        uc._book_repo.find_by_hash = AsyncMock(return_value=Ok(None))
        uc._book_repo.add = AsyncMock(return_value=Ok(42))
        uc._repo.update = AsyncMock(side_effect=lambda s: Ok(s))

        result = await uc(ReviewSubmissionInput(submission_id="sub-1", reviewed_by="admin"))

        assert isinstance(result, Ok)
        out = result.unwrap()
        assert out.submission.status == "approved"
        assert out.submission.book_id == 42
        # No transient book_id=0 should ever reach the persisted update.
        stored = uc._repo.update.call_args[0][0]
        assert stored.book_id == 42
        assert stored.book_id != 0

    async def test_auto_created_book_uses_actor_tenant(self) -> None:
        # P2-6: the approved submission must be published under the caller's
        # tenant (from TenantContext), not the hardcoded default tenant.
        uc = _make_use_case()
        uc._repo.get_by_id = AsyncMock(return_value=Ok(_submission()))
        uc._book_repo.find_by_hash = AsyncMock(return_value=Ok(None))
        uc._book_repo.add = AsyncMock(return_value=Ok(42))
        uc._repo.update = AsyncMock(side_effect=lambda s: Ok(s))

        TenantContext.set("actor-tenant-123")
        try:
            result = await uc(ReviewSubmissionInput(submission_id="sub-1", reviewed_by="admin"))
        finally:
            TenantContext.reset()

        assert isinstance(result, Ok)
        created_book = uc._book_repo.add.call_args[0][0]
        assert str(created_book.tenant_id) == "actor-tenant-123"

    async def test_duplicate_pre_check_returns_conflict(self) -> None:
        uc = _make_use_case()
        uc._repo.get_by_id = AsyncMock(return_value=Ok(_submission()))
        uc._book_repo.find_by_hash = AsyncMock(return_value=Ok(SimpleNamespace(id=99)))

        result = await uc(ReviewSubmissionInput(submission_id="sub-1", reviewed_by="admin"))

        assert isinstance(result, Err)
        assert result.error is AppError.CONFLICT
        # No book creation and no approve/update should happen.
        uc._book_repo.add.assert_not_called()
        uc._repo.update.assert_not_called()

    async def test_book_creation_failure_propagates(self) -> None:
        uc = _make_use_case()
        uc._repo.get_by_id = AsyncMock(return_value=Ok(_submission()))
        uc._book_repo.find_by_hash = AsyncMock(return_value=Ok(None))
        uc._book_repo.add = AsyncMock(return_value=Err(AppError.UNAVAILABLE))

        result = await uc(ReviewSubmissionInput(submission_id="sub-1", reviewed_by="admin"))

        assert isinstance(result, Err)
        assert result.error is AppError.UNAVAILABLE
        # Approval must not silently persist book_id=0.
        uc._repo.update.assert_not_called()

    async def test_explicit_book_id_skips_auto_create(self) -> None:
        uc = _make_use_case()
        uc._repo.get_by_id = AsyncMock(return_value=Ok(_submission()))
        uc._repo.update = AsyncMock(side_effect=lambda s: Ok(s))

        result = await uc(ReviewSubmissionInput(submission_id="sub-1", reviewed_by="admin", book_id=7))

        assert isinstance(result, Ok)
        assert result.unwrap().submission.book_id == 7
        uc._book_repo.add.assert_not_called()
        uc._book_repo.find_by_hash.assert_not_called()

    async def test_reject_flow(self) -> None:
        uc = _make_use_case()
        uc._repo.get_by_id = AsyncMock(return_value=Ok(_submission()))
        uc._repo.update = AsyncMock(side_effect=lambda s: Ok(s))

        result = await uc(ReviewSubmissionInput(submission_id="sub-1", reviewed_by="admin", action="rejected"))

        assert isinstance(result, Ok)
        assert result.unwrap().submission.status == "rejected"
        assert result.unwrap().submission.book_id is None

    async def test_non_pending_submission_conflicts(self) -> None:
        uc = _make_use_case()
        uc._repo.get_by_id = AsyncMock(return_value=Ok(_submission(status="approved")))

        result = await uc(ReviewSubmissionInput(submission_id="sub-1", reviewed_by="admin"))

        assert isinstance(result, Err)
        assert result.error is AppError.CONFLICT
