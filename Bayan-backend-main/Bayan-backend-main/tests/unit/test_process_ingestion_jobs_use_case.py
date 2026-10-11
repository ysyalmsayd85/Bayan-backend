"""Phase 3 — Unit tests for ProcessIngestionJobsUseCase.

Tests
─────
1. Job parsed, classified, dedup not found → published
2. Job parsed, classified, dedup not found, not confident → needs_review
3. Job parsed, dedup found → duplicate
4. Job with unparseable filename → failed
5. Empty pending queue → 0 processed
"""

from __future__ import annotations

from unittest.mock import AsyncMock, MagicMock

import pytest

from application.ports.external.file_storage_port import FileStoragePort
from application.ports.repositories.book_repo import BookRepo
from application.ports.repositories.ingestion_job_repo import IngestionJobRepo
from application.services.categorization_service import (
    CategorizationService,
    ClassificationOutcome,
)
from application.use_cases.process_ingestion_jobs_use_case import (
    ProcessIngestionJobsUseCase,
)
from shared.result import Ok

pytestmark = pytest.mark.asyncio

_TENANT_ID = "00000000000000000000000000000000"


def _mock_job(
    job_id: str = "job_001",
    object_key: str = "books/incoming/uuid/test.pdf",
    filename: str = "Test Title - Test Author.pdf",
    size_bytes: int = 1_048_576,
) -> dict:
    return {
        "id": job_id,
        "object_key": object_key,
        "original_filename": filename,
        "size_bytes": size_bytes,
        "status": "pending",
        "extracted_title": None,
        "extracted_author": None,
        "category_id": None,
        "classification_confidence": None,
        "book_id": None,
        "error_detail": None,
        "created_at": None,
        "updated_at": None,
    }


@pytest.fixture
def mock_job_repo() -> MagicMock:
    repo = MagicMock(spec=IngestionJobRepo)
    repo.fetch_pending = AsyncMock()
    repo.update_status = AsyncMock(return_value=Ok(None))
    repo.get_by_id = AsyncMock()
    repo.update_metadata = AsyncMock(return_value=Ok(None))
    return repo


@pytest.fixture
def mock_book_repo() -> MagicMock:
    repo = MagicMock(spec=BookRepo)
    repo.find_by_hash = AsyncMock()
    repo.add = AsyncMock()
    return repo


@pytest.fixture
def mock_categorizer() -> MagicMock:
    svc = MagicMock(spec=CategorizationService)
    svc.classify = AsyncMock()
    return svc


@pytest.fixture
def mock_file_storage() -> MagicMock:
    fs = MagicMock(spec=FileStoragePort)
    fs.get_public_url = AsyncMock()
    fs.delete_file = AsyncMock()
    return fs


@pytest.fixture
def use_case(
    mock_job_repo: MagicMock,
    mock_book_repo: MagicMock,
    mock_categorizer: MagicMock,
    mock_file_storage: MagicMock,
) -> ProcessIngestionJobsUseCase:
    return ProcessIngestionJobsUseCase(
        ingestion_job_repo=mock_job_repo,
        book_repo=mock_book_repo,
        categorization_service=mock_categorizer,
        file_storage=mock_file_storage,
    )


class TestProcessIngestionJobsUseCase:
    async def test_publish_when_confident_and_no_duplicate(
        self,
        use_case: ProcessIngestionJobsUseCase,
        mock_job_repo: MagicMock,
        mock_book_repo: MagicMock,
        mock_categorizer: MagicMock,
        mock_file_storage: MagicMock,
    ) -> None:
        """Confident classification + no duplicate → published."""
        mock_job_repo.fetch_pending.return_value = Ok(
            [
                _mock_job(filename="Physics 101 - Dr. Smith.pdf"),
            ]
        )
        mock_categorizer.classify.return_value = ClassificationOutcome(
            category_id=4,
            confident=True,
            matched_via="main",
            matched_pattern="فيزياء",
            is_subcategory=False,
        )
        mock_book_repo.find_by_hash.return_value = Ok(None)
        mock_book_repo.add.return_value = Ok(42)
        mock_file_storage.get_public_url.return_value = Ok("https://files.bayan.app/books/test.pdf")

        result = await use_case.drain_pending(limit=10)

        assert result.is_ok()
        assert result.unwrap() == 1
        mock_job_repo.update_status.assert_called_with(
            "job_001",
            status="published",
            book_id=42,
            extracted_title="Physics 101",
            extracted_author="Dr. Smith",
            category_id=4,
            classification_confidence=1.0,
        )

    async def test_needs_review_when_not_confident(
        self,
        use_case: ProcessIngestionJobsUseCase,
        mock_job_repo: MagicMock,
        mock_book_repo: MagicMock,
        mock_categorizer: MagicMock,
        mock_file_storage: MagicMock,
    ) -> None:
        """Not-confident classification + no duplicate → needs_review."""
        mock_job_repo.fetch_pending.return_value = Ok(
            [
                _mock_job(filename="Unknown Book - Some Author.pdf"),
            ]
        )
        mock_categorizer.classify.return_value = ClassificationOutcome(
            category_id=10,
            confident=False,
            matched_via="fallback",
            matched_pattern=None,
            is_subcategory=False,
        )
        mock_book_repo.find_by_hash.return_value = Ok(None)
        mock_book_repo.add.return_value = Ok(99)
        mock_file_storage.get_public_url.return_value = Ok("https://files.bayan.app/books/unknown.pdf")

        result = await use_case.drain_pending(limit=10)

        assert result.is_ok()
        mock_job_repo.update_status.assert_called_with(
            "job_001",
            status="needs_review",
            book_id=99,
            extracted_title="Unknown Book",
            extracted_author="Some Author",
            category_id=10,
            classification_confidence=0.0,
        )

    async def test_duplicate_when_hash_exists(
        self,
        use_case: ProcessIngestionJobsUseCase,
        mock_job_repo: MagicMock,
        mock_book_repo: MagicMock,
        mock_categorizer: MagicMock,
        mock_file_storage: MagicMock,
    ) -> None:
        """Existing book_hash → duplicate."""
        mock_job_repo.fetch_pending.return_value = Ok(
            [
                _mock_job(filename="Duplicate Book - Dup Author.pdf"),
            ]
        )
        mock_categorizer.classify.return_value = ClassificationOutcome(
            category_id=5,
            confident=True,
            matched_via="main",
            matched_pattern="تاريخ",
            is_subcategory=False,
        )

        existing_book = MagicMock()
        existing_book.id = 7
        mock_book_repo.find_by_hash.return_value = Ok(existing_book)

        result = await use_case.drain_pending(limit=10)

        assert result.is_ok()
        mock_book_repo.add.assert_not_called()
        mock_job_repo.update_status.assert_called_with(
            "job_001",
            status="duplicate",
            book_id=7,
            extracted_title="Duplicate Book",
            extracted_author="Dup Author",
            category_id=5,
            classification_confidence=1.0,
        )

    async def test_parseable_hidden_file_proceeds(
        self,
        use_case: ProcessIngestionJobsUseCase,
        mock_job_repo: MagicMock,
        mock_book_repo: MagicMock,
        mock_categorizer: MagicMock,
        mock_file_storage: MagicMock,
    ) -> None:
        """A hidden-file name (.hidden_file.pdf) is parsed as title."""
        mock_job_repo.fetch_pending.return_value = Ok(
            [
                _mock_job(filename=".hidden_file.pdf"),
            ]
        )
        mock_categorizer.classify.return_value = ClassificationOutcome(
            category_id=10,
            confident=False,
            matched_via="fallback",
            matched_pattern=None,
            is_subcategory=False,
        )
        mock_book_repo.find_by_hash.return_value = Ok(None)
        mock_book_repo.add.return_value = Ok(1)
        mock_file_storage.get_public_url.return_value = Ok("https://files.bayan.app/books/hidden.pdf")

        result = await use_case.drain_pending(limit=10)

        assert result.is_ok()
        assert result.unwrap() == 1

    async def test_empty_queue_returns_zero(
        self,
        use_case: ProcessIngestionJobsUseCase,
        mock_job_repo: MagicMock,
    ) -> None:
        """No pending jobs → 0 processed."""
        mock_job_repo.fetch_pending.return_value = Ok([])

        result = await use_case.drain_pending(limit=10)

        assert result.is_ok()
        assert result.unwrap() == 0

    # ── Phase 4: reprocess_from_review ─────────────────────────────────────
    async def test_reprocess_needs_review_publishes(
        self,
        use_case: ProcessIngestionJobsUseCase,
        mock_job_repo: MagicMock,
        mock_book_repo: MagicMock,
        mock_file_storage: MagicMock,
    ) -> None:
        """needs_review job with corrected data → published."""
        job = {
            "id": "job_001",
            "object_key": "books/test.pdf",
            "size_bytes": 1_048_576,
            "status": "needs_review",
            "extracted_title": "Old Title",
            "extracted_author": "",
            "category_id": 10,
            "book_id": None,
        }

        async def get_by_id_side(_id: str):
            return Ok(job)

        mock_job_repo.get_by_id = AsyncMock(side_effect=get_by_id_side)

        async def update_status_side(_id: str, **kwargs):
            if "book_id" in kwargs:
                job["book_id"] = kwargs["book_id"]
            if "status" in kwargs:
                job["status"] = kwargs["status"]
            return Ok(None)

        mock_job_repo.update_status = AsyncMock(side_effect=update_status_side)

        mock_book_repo.find_by_hash.return_value = Ok(None)
        mock_book_repo.add.return_value = Ok(42)
        mock_file_storage.get_public_url.return_value = Ok("https://files.bayan.app/books/test.pdf")

        result = await use_case.reprocess_from_review(
            "job_001",
            title="Corrected Title",
            author="Real Author",
            category_id=5,
        )

        assert result.is_ok()
        assert result.unwrap() == 42
        mock_job_repo.update_metadata.assert_called_once_with(
            "job_001",
            title="Corrected Title",
            author="Real Author",
            category_id=5,
        )
        mock_job_repo.update_status.assert_called()
        final_call = mock_job_repo.update_status.call_args_list[-1]
        assert final_call[1]["status"] == "published"

    async def test_reprocess_duplicate_returns_err(
        self,
        use_case: ProcessIngestionJobsUseCase,
        mock_job_repo: MagicMock,
        mock_book_repo: MagicMock,
    ) -> None:
        """reprocess_from_review with existing hash → Err."""
        mock_job_repo.get_by_id.return_value = Ok(
            {
                "id": "job_001",
                "object_key": "books/test.pdf",
                "size_bytes": 1_048_576,
                "status": "needs_review",
                "extracted_title": "Title",
                "extracted_author": "Author",
                "category_id": 10,
                "book_id": None,
            }
        )
        existing_book = MagicMock()
        existing_book.id = 7
        mock_book_repo.find_by_hash.return_value = Ok(existing_book)

        result = await use_case.reprocess_from_review("job_001")

        assert result.is_err()
        assert "Duplicate" in result.unwrap_err()

    async def test_reprocess_not_found_returns_err(
        self,
        use_case: ProcessIngestionJobsUseCase,
        mock_job_repo: MagicMock,
    ) -> None:
        """reprocess_from_review for missing job → Err."""
        mock_job_repo.get_by_id.return_value = Ok(None)

        result = await use_case.reprocess_from_review("nonexistent")

        assert result.is_err()
        assert "not found" in result.unwrap_err().lower()

    async def test_reprocess_wrong_status_returns_err(
        self,
        use_case: ProcessIngestionJobsUseCase,
        mock_job_repo: MagicMock,
    ) -> None:
        """reprocess_from_review on a 'failed' job → Err."""
        mock_job_repo.get_by_id.return_value = Ok(
            {
                "id": "job_001",
                "object_key": "books/test.pdf",
                "size_bytes": 1_048_576,
                "status": "failed",
                "extracted_title": "Title",
                "extracted_author": "Author",
                "category_id": 10,
                "book_id": None,
            }
        )

        result = await use_case.reprocess_from_review("job_001")

        assert result.is_err()
        assert "failed" in result.unwrap_err()

    async def test_reprocess_needs_title(
        self,
        use_case: ProcessIngestionJobsUseCase,
        mock_job_repo: MagicMock,
    ) -> None:
        """reprocess_from_review when both old and new title are empty → Err."""
        mock_job_repo.get_by_id.return_value = Ok(
            {
                "id": "job_001",
                "object_key": "books/test.pdf",
                "size_bytes": 1_048_576,
                "status": "needs_review",
                "extracted_title": None,
                "extracted_author": "",
                "category_id": 10,
                "book_id": None,
            }
        )

        result = await use_case.reprocess_from_review("job_001", title=None)

        assert result.is_err()
        assert "title" in result.unwrap_err().lower()

    # ── Phase 4: retry_job ─────────────────────────────────────────────────
    async def test_retry_failed_job(
        self,
        use_case: ProcessIngestionJobsUseCase,
        mock_job_repo: MagicMock,
    ) -> None:
        """retry_job on a failed job → pending."""
        mock_job_repo.get_by_id.return_value = Ok(
            {
                "id": "job_001",
                "status": "failed",
                "object_key": "books/test.pdf",
            }
        )
        mock_job_repo.update_status.return_value = Ok(None)

        result = await use_case.retry_job("job_001")

        assert result.is_ok()
        mock_job_repo.update_status.assert_called_with(
            "job_001",
            status="pending",
            error_detail=None,
        )

    async def test_retry_not_found(
        self,
        use_case: ProcessIngestionJobsUseCase,
        mock_job_repo: MagicMock,
    ) -> None:
        """retry_job on nonexistent job → Err."""
        mock_job_repo.get_by_id.return_value = Ok(None)

        result = await use_case.retry_job("nonexistent")

        assert result.is_err()

    async def test_retry_non_failed(
        self,
        use_case: ProcessIngestionJobsUseCase,
        mock_job_repo: MagicMock,
    ) -> None:
        """retry_job on non-failed job → Err."""
        mock_job_repo.get_by_id.return_value = Ok(
            {
                "id": "job_001",
                "status": "published",
            }
        )

        result = await use_case.retry_job("job_001")

        assert result.is_err()
