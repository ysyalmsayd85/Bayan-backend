"""Phase 3 tests — F5 (size revalidation) and F8 (AI streaming error signaling)."""

from __future__ import annotations

import pytest

try:
    from unittest.mock import AsyncMock
except Exception:  # pragma: no cover - py<3.8
    from unittest.mock import AsyncMock

from application.use_cases.create_ingestion_jobs_use_case import (
    CreateIngestionJobsInput,
    CreateIngestionJobsUseCase,
    IngestItem,
)
from shared.errors import AppError
from shared.result import Err, Ok

# ══════════════════════════════════════════════════════════════════════════════
# F5 — presigned-upload size revalidation
# ══════════════════════════════════════════════════════════════════════════════


class TestCreateIngestionJobsSizeRevalidation:
    @pytest.fixture
    def use_case(self) -> CreateIngestionJobsUseCase:
        return CreateIngestionJobsUseCase(
            file_storage=AsyncMock(),
            ingestion_job_repo=AsyncMock(),
        )

    async def test_oversized_file_fails_with_size_mismatch(self, use_case: CreateIngestionJobsUseCase) -> None:
        # Declared as a normal file; actual object is much larger.
        use_case._file_storage.get_file_size = AsyncMock(return_value=Ok(500_000_000))
        use_case._ingestion_job_repo.save_batch = AsyncMock(
            return_value=Ok(
                [
                    {
                        "id": "job-size",
                        "object_key": "k1.pdf",
                        "original_filename": "f1.pdf",
                        "size_bytes": 500_000_000,
                        "status": "failed",
                        "kind": "file",
                        "error_detail": "SIZE_MISMATCH: actual 500000000 bytes exceeds limit of 1000000 bytes",
                    },
                ]
            ),
        )

        result = await use_case(
            CreateIngestionJobsInput(
                items=(IngestItem(object_key="k1.pdf", filename="f1.pdf"),),
                max_file_size_bytes=1_000_000,
                max_archive_size_bytes=0,
            )
        )
        assert result.is_ok()
        job = result.unwrap().jobs[0]
        assert job.status == "failed"
        assert "SIZE_MISMATCH" in job.error_detail

    async def test_oversized_archive_fails_against_archive_limit(self, use_case: CreateIngestionJobsUseCase) -> None:
        use_case._file_storage.get_file_size = AsyncMock(return_value=Ok(2 * 1024 * 1024))
        use_case._ingestion_job_repo.save_batch = AsyncMock(
            return_value=Ok(
                [
                    {
                        "id": "job-arch",
                        "object_key": "k2.zip",
                        "original_filename": "arch.zip",
                        "size_bytes": 2 * 1024 * 1024,
                        "status": "failed",
                        "kind": "archive",
                        "error_detail": "SIZE_MISMATCH",
                    },
                ]
            ),
        )

        result = await use_case(
            CreateIngestionJobsInput(
                items=(IngestItem(object_key="k2.zip", filename="arch.zip"),),
                max_file_size_bytes=1_000_000,
                max_archive_size_bytes=1 * 1024 * 1024,
            )
        )
        assert result.is_ok()
        job = result.unwrap().jobs[0]
        assert job.status == "failed"
        assert "SIZE_MISMATCH" in job.error_detail

    async def test_under_limit_passes(self, use_case: CreateIngestionJobsUseCase) -> None:
        use_case._file_storage.get_file_size = AsyncMock(return_value=Ok(500))
        use_case._ingestion_job_repo.save_batch = AsyncMock(
            return_value=Ok(
                [
                    {
                        "id": "job-ok",
                        "object_key": "k3.pdf",
                        "original_filename": "f3.pdf",
                        "size_bytes": 500,
                        "status": "pending",
                        "kind": "file",
                        "error_detail": None,
                    },
                ]
            ),
        )

        result = await use_case(
            CreateIngestionJobsInput(
                items=(IngestItem(object_key="k3.pdf", filename="f3.pdf"),),
                max_file_size_bytes=10_000,
                max_archive_size_bytes=0,
            )
        )
        assert result.is_ok()
        job = result.unwrap().jobs[0]
        assert job.status == "pending"
        assert job.error_detail is None

    async def test_no_limits_disables_revalidation(self, use_case: CreateIngestionJobsUseCase) -> None:
        use_case._file_storage.get_file_size = AsyncMock(return_value=Ok(999_999_999))
        use_case._ingestion_job_repo.save_batch = AsyncMock(
            return_value=Ok(
                [
                    {
                        "id": "job-nolim",
                        "object_key": "k4.pdf",
                        "original_filename": "f4.pdf",
                        "size_bytes": 999_999_999,
                        "status": "pending",
                        "kind": "file",
                        "error_detail": None,
                    },
                ]
            ),
        )

        result = await use_case(
            CreateIngestionJobsInput(
                items=(IngestItem(object_key="k4.pdf", filename="f4.pdf"),),
            )
        )
        assert result.is_ok()
        assert result.unwrap().jobs[0].status == "pending"

    async def test_missing_object_still_fails(self, use_case: CreateIngestionJobsUseCase) -> None:
        use_case._file_storage.get_file_size = AsyncMock(return_value=Err(AppError.NOT_FOUND))
        use_case._ingestion_job_repo.save_batch = AsyncMock(
            return_value=Ok(
                [
                    {
                        "id": "job-miss",
                        "object_key": "missing.pdf",
                        "original_filename": "missing.pdf",
                        "size_bytes": 0,
                        "status": "failed",
                        "kind": "file",
                        "error_detail": "Object not found in storage: missing.pdf",
                    },
                ]
            ),
        )

        result = await use_case(
            CreateIngestionJobsInput(
                items=(IngestItem(object_key="missing.pdf", filename="missing.pdf"),),
                max_file_size_bytes=100_000,
            )
        )
        assert result.is_ok()
        assert "Object not found" in result.unwrap().jobs[0].error_detail


# ══════════════════════════════════════════════════════════════════════════════
# F8 — AI streaming error signaling
# ══════════════════════════════════════════════════════════════════════════════


def _make_gateway(primary, fallback=None):
    from infrastructure.adapters.llm_gateway import LlmGateway

    return LlmGateway(primary=primary, fallback=fallback, circuit_breaker_threshold=10)


class _FailingStream:
    """Provider whose generate_chat_reply_stream raises mid-stream."""

    def __init__(self, exc: Exception) -> None:
        self._exc = exc

    async def generate_chat_reply_stream(self, system_prompt, chat_history, user_message):
        raise self._exc
        yield  # pragma: no cover


class _YieldingStream:
    """Provider whose generate_chat_reply_stream yields tokens."""

    def __init__(self, *tokens: str) -> None:
        self._tokens = tokens

    async def generate_chat_reply_stream(self, system_prompt, chat_history, user_message):
        for t in self._tokens:
            yield t


class TestLlmStreamingErrorSignal:
    async def test_single_provider_failure_yields_error_marker(self) -> None:
        gateway = _make_gateway(primary=_FailingStream(TimeoutError("boom")))

        tokens = []
        async for token in gateway.generate_chat_reply_stream("sys", [], "hello"):
            tokens.append(token)

        assert tokens == ["[GENERATION_ERROR]"]

    async def test_primary_and_fallback_failure_yields_error_marker(self) -> None:
        gateway = _make_gateway(
            primary=_FailingStream(TimeoutError("primary down")),
            fallback=_FailingStream(OSError("fallback down")),
        )

        tokens = []
        async for token in gateway.generate_chat_reply_stream("sys", [], "hello"):
            tokens.append(token)

        assert tokens == ["[GENERATION_ERROR]"]

    async def test_fallback_recovers_and_yields_tokens(self) -> None:
        gateway = _make_gateway(
            primary=_FailingStream(TimeoutError("primary down")),
            fallback=_YieldingStream("a", "b", "c"),
        )

        tokens = []
        async for token in gateway.generate_chat_reply_stream("sys", [], "hello"):
            tokens.append(token)

        assert tokens == ["a", "b", "c"]

    async def test_healthy_primary_yields_tokens(self) -> None:
        gateway = _make_gateway(primary=_YieldingStream("x", "y"))

        tokens = []
        async for token in gateway.generate_chat_reply_stream("sys", [], "hello"):
            tokens.append(token)

        assert tokens == ["x", "y"]
