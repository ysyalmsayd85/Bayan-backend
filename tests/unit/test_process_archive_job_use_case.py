"""Phase 6/7 — Unit tests for ProcessArchiveJobUseCase.

Tests
─────
1.  Zip with 3 valid books in 2 folders → folder hint respected, child jobs
    created, junk file skipped, nested archive rejected.
2.  Zip-bomb compression ratio → job fails.
3.  Max entries exceeded → job fails.
4.  Empty archive → 0 child jobs, status published.
5.  Non-archive job → Err.
6.  Tar archive extraction → books uploaded, child jobs created.
7.  Tgz archive extraction → books uploaded, child jobs created.
8.  Tar archive empty → 0 child jobs, published.
9.  Tar nested entries rejected.
10. Unsupported archive type in job → fails with error.
11. Archive not found → Err.
12. Archive wrong status → Err.
13. Drain pending archives → processes multiple jobs.
14. Drain pending no jobs → 0 processed.
"""

from __future__ import annotations

import io
import tarfile
import unittest
import zipfile
from unittest.mock import AsyncMock, MagicMock, patch

import pytest

from application.ports.external.file_storage_port import FileStoragePort
from application.ports.repositories.ingestion_job_repo import IngestionJobRepo
from application.use_cases.process_archive_job_use_case import (
    ProcessArchiveJobUseCase,
)
from shared.result import Ok, Result

pytestmark = pytest.mark.asyncio


def _make_zip(entries: dict[str, bytes]) -> bytes:
    """Build an in-memory zip from {path_in_archive: content_bytes}."""
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w", zipfile.ZIP_DEFLATED) as zf:
        for path, content in entries.items():
            zf.writestr(path, content)
    return buf.getvalue()


def _make_tar(entries: dict[str, bytes], mode: str = "w") -> bytes:
    """Build an in-memory tar from {path_in_archive: content_bytes}."""
    buf = io.BytesIO()
    with tarfile.open(fileobj=buf, mode=mode) as tf:  # type: ignore[call-overload]
        for path, content in entries.items():
            info = tarfile.TarInfo(name=path)
            info.size = len(content)
            tf.addfile(info, io.BytesIO(content))
    return buf.getvalue()


def _make_pending_archive_job(
    job_id: str = "archive_001",
    object_key: str = "books/archives/uuid/collection.zip",
    filename: str = "collection.zip",
    size_bytes: int = 1_000_000,
    status: str = "pending",
) -> dict:
    return {
        "id": job_id,
        "object_key": object_key,
        "original_filename": filename,
        "size_bytes": size_bytes,
        "status": status,
        "kind": "archive",
        "parent_job_id": None,
        "classification_hint": None,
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
    repo.get_by_id = AsyncMock()
    repo.update_status = AsyncMock(return_value=Ok(None))
    repo.save_batch = AsyncMock(return_value=Ok([]))
    repo.fetch_pending = AsyncMock()
    return repo


@pytest.fixture
def mock_file_storage() -> MagicMock:
    fs = MagicMock(spec=FileStoragePort)
    fs.download_to_path = AsyncMock()
    fs.save_file = AsyncMock()
    return fs


@pytest.fixture
def use_case(
    mock_job_repo: MagicMock,
    mock_file_storage: MagicMock,
) -> ProcessArchiveJobUseCase:
    return ProcessArchiveJobUseCase(
        ingestion_job_repo=mock_job_repo,
        file_storage=mock_file_storage,
    )


class TestProcessArchiveJobUseCase:
    async def test_extract_valid_books_with_folder_hints(
        self,
        use_case: ProcessArchiveJobUseCase,
        mock_job_repo: MagicMock,
        mock_file_storage: MagicMock,
    ) -> None:
        """Zip with 3 valid books in 2 folders + 1 junk file + 1 nested zip.

        Expect: 3 uploaded, 1 skipped (junk), 1 rejected (nested zip),
        folder names passed as classification_hint.
        """
        archive_data = _make_zip(
            {
                "science/physics/book1.pdf": b"pdf content 1",
                "science/chemistry/book2.pdf": b"pdf content 2",
                "literature/novel.epub": b"epub content",
                "cover.jpg": b"image data",
                "nested.zip": b"nested archive content",
            }
        )
        mock_job_repo.get_by_id.return_value = Ok(
            _make_pending_archive_job(),
        )

        # download_to_path writes the zip to a file; we simulate that
        # by writing the zip to the target path in the side effect.
        async def fake_download(object_key: str, local_path: str) -> Ok:
            with open(local_path, "wb") as f:
                f.write(archive_data)
            return Ok(None)

        mock_file_storage.download_to_path.side_effect = fake_download
        mock_file_storage.save_file.return_value = Ok(
            "https://files.bayan.app/books/incoming/uuid/book1.pdf",
        )

        result = await use_case("archive_001")

        assert result.is_ok()
        stats = result.unwrap()
        assert stats.total_entries == 5
        assert stats.skipped == 1
        assert stats.rejected_nested == 1
        assert stats.uploaded == 3
        assert stats.failed == 0

        # save_batch should have been called with 3 child jobs
        assert mock_file_storage.save_file.call_count == 3
        assert mock_job_repo.save_batch.call_count == 1
        saved_calls = mock_job_repo.save_batch.call_args_list
        saved_jobs = saved_calls[0][0][0]
        assert len(saved_jobs) == 3

        # Check classification_hints from folder paths
        hints = {j.get("classification_hint") for j in saved_jobs}
        assert "science/physics" in hints
        assert "science/chemistry" in hints
        assert "literature" in hints

        # Check all child jobs link to parent
        for j in saved_jobs:
            assert j["parent_job_id"] == "archive_001"
            assert j["kind"] == "file"
            assert j["status"] == "pending"

        # Archive job marked as published (extracted)
        status_calls = mock_job_repo.update_status.call_args_list
        final_status = status_calls[-1]
        assert final_status[1]["status"] == "published"

    async def test_zip_bomb_rejected(
        self,
        use_case: ProcessArchiveJobUseCase,
        mock_job_repo: MagicMock,
        mock_file_storage: MagicMock,
    ) -> None:
        """An entry with extreme compression ratio fails the job."""
        mock_job_repo.get_by_id.return_value = Ok(
            _make_pending_archive_job(),
        )

        # Build a zip where one entry has tiny compressed size vs huge
        # uncompressed — we can't control ZIP_DEFLATED that precisely,
        # so we patch ZipFile.infolist to return a fake Info with a
        # huge ratio.
        archive_data = _make_zip({"legit.pdf": b"a" * 100})
        with zipfile.ZipFile(io.BytesIO(archive_data), "r") as zf:
            orig_infos = zf.infolist()

        assert len(orig_infos) == 1
        bomb_info = orig_infos[0]
        # Simulate: 1 byte compressed, 10 KB uncompressed → ratio 10240:1
        object.__setattr__(bomb_info, "file_size", 10_240)
        object.__setattr__(bomb_info, "compress_size", 1)

        async def fake_download(object_key: str, local_path: str) -> Ok:
            with open(local_path, "wb") as f:
                f.write(archive_data)
            return Ok(None)

        mock_file_storage.download_to_path.side_effect = fake_download

        with patch("zipfile.ZipFile.infolist", return_value=[bomb_info]):
            result = await use_case(
                "archive_001",
                max_compression_ratio=100,
            )

        assert result.is_err()
        assert "compression ratio" in result.unwrap_err().lower()

        # Archive job marked as failed
        mock_job_repo.update_status.assert_called_with(
            "archive_001",
            status="failed",
            error_detail=unittest.mock.ANY,
        )

    async def test_max_entries_exceeded(
        self,
        use_case: ProcessArchiveJobUseCase,
        mock_job_repo: MagicMock,
        mock_file_storage: MagicMock,
    ) -> None:
        """An archive with more entries than max_entries fails."""
        mock_job_repo.get_by_id.return_value = Ok(
            _make_pending_archive_job(),
        )

        archive_data = _make_zip({f"book{i}.pdf": b"content" for i in range(10)})

        async def fake_download(object_key: str, local_path: str) -> Ok:
            with open(local_path, "wb") as f:
                f.write(archive_data)
            return Ok(None)

        mock_file_storage.download_to_path.side_effect = fake_download

        result = await use_case("archive_001", max_entries=5)

        assert result.is_err()
        assert "archive exceeds max entries" in result.unwrap_err().lower()

    async def test_empty_archive(
        self,
        use_case: ProcessArchiveJobUseCase,
        mock_job_repo: MagicMock,
        mock_file_storage: MagicMock,
    ) -> None:
        """An archive with no book entries → 0 child jobs, published."""
        mock_job_repo.get_by_id.return_value = Ok(
            _make_pending_archive_job(),
        )

        archive_data = _make_zip({})

        async def fake_download(object_key: str, local_path: str) -> Ok:
            with open(local_path, "wb") as f:
                f.write(archive_data)
            return Ok(None)

        mock_file_storage.download_to_path.side_effect = fake_download

        result = await use_case("archive_001")

        assert result.is_ok()
        stats = result.unwrap()
        assert stats.total_entries == 0
        assert stats.uploaded == 0

        # save_batch not called for empty child list
        mock_job_repo.save_batch.assert_not_called()
        # But archive is still marked published
        status_calls = mock_job_repo.update_status.call_args_list
        assert any(call[1].get("status") == "published" for call in status_calls)

    async def test_tar_extraction_valid_books(
        self,
        use_case: ProcessArchiveJobUseCase,
        mock_job_repo: MagicMock,
        mock_file_storage: MagicMock,
    ) -> None:
        """Tar with 2 valid books + 1 junk + 1 nested tar → 2 uploaded, 1 skipped, 1 rejected."""
        archive_data = _make_tar(
            {
                "math/algebra.pdf": b"pdf content",
                "history/book.pdf": b"more pdf",
                "cover.jpg": b"image data",
                "nested.tar": b"nested tar content",
            }
        )
        mock_job_repo.get_by_id.return_value = Ok(
            _make_pending_archive_job(filename="collection.tar"),
        )

        async def fake_download(object_key: str, local_path: str) -> Ok:
            with open(local_path, "wb") as f:
                f.write(archive_data)
            return Ok(None)

        mock_file_storage.download_to_path.side_effect = fake_download
        mock_file_storage.save_file.return_value = Ok(
            "https://files.bayan.app/books/incoming/uuid/book.pdf",
        )

        result = await use_case("archive_001")

        assert result.is_ok()
        stats = result.unwrap()
        assert stats.total_entries == 4
        assert stats.skipped == 1
        assert stats.rejected_nested == 1
        assert stats.uploaded == 2
        assert stats.failed == 0

        saved_calls = mock_job_repo.save_batch.call_args_list
        saved_jobs = saved_calls[0][0][0]
        assert len(saved_jobs) == 2

        hints = {j.get("classification_hint") for j in saved_jobs}
        assert "math" in hints
        assert "history" in hints

        for j in saved_jobs:
            assert j["parent_job_id"] == "archive_001"
            assert j["kind"] == "file"
            assert j["status"] == "pending"

    async def test_tgz_extraction(
        self,
        use_case: ProcessArchiveJobUseCase,
        mock_job_repo: MagicMock,
        mock_file_storage: MagicMock,
    ) -> None:
        """Gzip-compressed tar (.tgz / .tar.gz) works."""
        archive_data = _make_tar({"book.pdf": b"pdf content"}, mode="w:gz")
        mock_job_repo.get_by_id.return_value = Ok(
            _make_pending_archive_job(filename="collection.tgz"),
        )

        async def fake_download(object_key: str, local_path: str) -> Ok:
            with open(local_path, "wb") as f:
                f.write(archive_data)
            return Ok(None)

        mock_file_storage.download_to_path.side_effect = fake_download
        mock_file_storage.save_file.return_value = Ok(
            "https://files.bayan.app/books/incoming/uuid/book.pdf",
        )

        result = await use_case("archive_001")

        assert result.is_ok()
        stats = result.unwrap()
        assert stats.uploaded == 1
        assert stats.total_entries == 1

    async def test_upload_failure_logging_is_robust(
        self,
        use_case: ProcessArchiveJobUseCase,
        mock_job_repo: MagicMock,
        mock_file_storage: MagicMock,
    ) -> None:
        """A failed upload (error is not an enum, so no ``.name``) must not crash.

        Regression for the ``'coroutine' object has no attribute 'name'``
        AttributeError that escaped in the tar upload path.  The archive is
        still processed; the failed entry is counted, and members beyond
        ``max_entries`` still fail the job.
        """
        archive_data = _make_tar({f"book{i}.pdf": b"c" for i in range(4)})
        mock_job_repo.get_by_id.return_value = Ok(
            _make_pending_archive_job(filename="partial.tar"),
        )

        async def fake_download(object_key: str, local_path: str) -> Ok:
            with open(local_path, "wb") as f:
                f.write(archive_data)
            return Ok(None)

        mock_file_storage.download_to_path.side_effect = fake_download
        mock_file_storage.save_file.return_value = Result.err("storage backend unavailable")

        result = await use_case("archive_001", max_entries=5)

        assert result.is_ok()
        stats = result.unwrap()
        assert stats.uploaded == 0
        assert stats.failed == 4
        assert stats.total_entries == 4

    async def test_tar_empty(
        self,
        use_case: ProcessArchiveJobUseCase,
        mock_job_repo: MagicMock,
        mock_file_storage: MagicMock,
    ) -> None:
        """Empty tar → 0 child jobs, published."""
        archive_data = _make_tar({})
        mock_job_repo.get_by_id.return_value = Ok(
            _make_pending_archive_job(filename="empty.tar"),
        )

        async def fake_download(object_key: str, local_path: str) -> Ok:
            with open(local_path, "wb") as f:
                f.write(archive_data)
            return Ok(None)

        mock_file_storage.download_to_path.side_effect = fake_download

        result = await use_case("archive_001")

        assert result.is_ok()
        stats = result.unwrap()
        assert stats.total_entries == 0
        assert stats.uploaded == 0
        mock_job_repo.save_batch.assert_not_called()

    async def test_tar_max_entries_exceeded(
        self,
        use_case: ProcessArchiveJobUseCase,
        mock_job_repo: MagicMock,
        mock_file_storage: MagicMock,
    ) -> None:
        """Tar with more entries than max → fails."""
        archive_data = _make_tar({f"book{i}.pdf": b"c" for i in range(10)})
        mock_job_repo.get_by_id.return_value = Ok(
            _make_pending_archive_job(filename="large.tar"),
        )

        async def fake_download(object_key: str, local_path: str) -> Ok:
            with open(local_path, "wb") as f:
                f.write(archive_data)
            return Ok(None)

        mock_file_storage.download_to_path.side_effect = fake_download

        result = await use_case("archive_001", max_entries=5)

        assert result.is_err()
        assert "max entries" in result.unwrap_err().lower()

    async def test_unsupported_archive_type(
        self,
        use_case: ProcessArchiveJobUseCase,
        mock_job_repo: MagicMock,
    ) -> None:
        """A job with .rar original_filename → fails early."""
        job = _make_pending_archive_job(filename="bad.rar")
        mock_job_repo.get_by_id.return_value = Ok(job)

        result = await use_case("archive_001")

        assert result.is_err()
        assert "unsupported archive type" in result.unwrap_err().lower()
        mock_job_repo.update_status.assert_called_with(
            "archive_001",
            status="failed",
            error_detail=unittest.mock.ANY,
        )

    async def test_non_archive_job_returns_err(
        self,
        use_case: ProcessArchiveJobUseCase,
        mock_job_repo: MagicMock,
    ) -> None:
        """A 'file' kind job passed to the archive use case → Err."""
        file_job = _make_pending_archive_job()
        file_job["kind"] = "file"
        mock_job_repo.get_by_id.return_value = Ok(file_job)

        result = await use_case("archive_001")

        assert result.is_err()
        assert "not an archive" in result.unwrap_err()

    async def test_archive_not_found(
        self,
        use_case: ProcessArchiveJobUseCase,
        mock_job_repo: MagicMock,
    ) -> None:
        """Missing archive job → Err."""
        mock_job_repo.get_by_id.return_value = Ok(None)

        result = await use_case("nonexistent")
        assert result.is_err()
        assert "not found" in result.unwrap_err()

    async def test_archive_wrong_status(
        self,
        use_case: ProcessArchiveJobUseCase,
        mock_job_repo: MagicMock,
    ) -> None:
        """An already-published archive job → Err."""
        mock_job_repo.get_by_id.return_value = Ok(
            _make_pending_archive_job(status="published"),
        )

        result = await use_case("archive_001")
        assert result.is_err()
        assert "published" in result.unwrap_err()

    async def test_drain_pending_archives(
        self,
        use_case: ProcessArchiveJobUseCase,
        mock_job_repo: MagicMock,
        mock_file_storage: MagicMock,
    ) -> None:
        """drain_pending_archives processes multiple pending archive jobs."""
        mock_job_repo.fetch_pending.return_value = Ok(
            [
                _make_pending_archive_job(job_id="arch_001"),
                _make_pending_archive_job(job_id="arch_002"),
            ]
        )

        # Each archive get_by_id should return a pending archive
        async def get_by_id_side(job_id: str) -> Ok:
            return Ok(_make_pending_archive_job(job_id=job_id))

        mock_job_repo.get_by_id.side_effect = get_by_id_side

        archive_data = _make_zip({"book.pdf": b"content"})

        async def fake_download(object_key: str, local_path: str) -> Ok:
            with open(local_path, "wb") as f:
                f.write(archive_data)
            return Ok(None)

        mock_file_storage.download_to_path.side_effect = fake_download
        mock_file_storage.save_file.return_value = Ok("https://files.bayan.app/books/incoming/uuid/book.pdf")
        mock_job_repo.save_batch.return_value = Ok([{"id": "child_001"}])

        result = await use_case.drain_pending_archives(limit=10)

        assert result.is_ok()
        assert result.unwrap() == 2

    async def test_drain_pending_no_jobs(
        self,
        use_case: ProcessArchiveJobUseCase,
        mock_job_repo: MagicMock,
    ) -> None:
        """No pending archive jobs → 0 processed."""
        mock_job_repo.fetch_pending.return_value = Ok([])

        result = await use_case.drain_pending_archives(limit=10)

        assert result.is_ok()
        assert result.unwrap() == 0
