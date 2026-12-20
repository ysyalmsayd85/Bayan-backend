from __future__ import annotations

from typing import Protocol, runtime_checkable

from shared.errors import AppError
from shared.result import Result


@runtime_checkable
class IngestionJobRepo(Protocol):
    """Outbound port for ingestion job persistence."""

    async def save_batch(
        self,
        jobs: list[dict],
    ) -> Result[list[dict], AppError]: ...

    async def fetch_pending(
        self,
        limit: int = 10,
        kind: str = "file",
    ) -> Result[list[dict], AppError]:
        """Return up to *limit* pending jobs of the given *kind*.

        The adapter SHOULD order by ``created_at ASC`` so older jobs
        are processed first.
        """
        ...

    async def claim_pending(
        self,
        limit: int = 10,
        kind: str = "file",
    ) -> Result[list[dict], AppError]:
        """Atomically claim pending jobs and mark them as processing."""
        ...

    async def get_by_id(self, job_id: str) -> Result[dict | None, AppError]:
        """Return a single job dict, or ``None`` if not found."""
        ...

    async def list_jobs(
        self,
        *,
        status: str | None = None,
        page: int = 1,
        page_size: int = 20,
    ) -> Result[tuple[list[dict], int], AppError]:
        """Paginated listing of ingestion jobs, optionally filtered by status.

        Returns ``(items, total_count)``.
        """
        ...

    async def update_status(
        self,
        job_id: str,
        *,
        status: str,
        book_id: int | None = None,
        extracted_title: str | None = None,
        extracted_author: str | None = None,
        category_id: int | None = None,
        classification_confidence: float | None = None,
        error_detail: str | None = None,
        expected_status: str | None = None,
    ) -> Result[None, AppError]:
        """Atomically update a job's status and optional result fields.

        Parameters
        ----------
        job_id:
            UUID hex string identifying the job row.
        status:
            New status literal — one of ``processing`` | ``published`` |
            ``needs_review`` | ``duplicate`` | ``failed``.
        book_id:
            When ``status='published'`` or ``status='duplicate'``, the
            DB identity of the created or matched ``Book`` row.
        extracted_title:
            The title parsed from the filename.
        extracted_author:
            The author parsed from the filename.
        category_id:
            The category assigned by the classifier.
        classification_confidence:
            Whether the classifier was confident.
        error_detail:
            When ``status='failed'``, a human-readable reason.
        """
        ...

    async def update_metadata(
        self,
        job_id: str,
        *,
        title: str | None = None,
        author: str | None = None,
        category_id: int | None = None,
    ) -> Result[None, AppError]:
        """Update editable metadata fields on a job without changing status."""
        ...

    async def delete(self, job_id: str) -> Result[None, AppError]:
        """Delete a job row by id. Returns ``Ok`` even if the row did not exist."""
        ...

    async def get_child_counts(
        self,
        parent_job_id: str,
    ) -> Result[dict[str, int], AppError]:
        """Return counts of child jobs grouped by status for a given parent.

        Returns a dict like ``{"published": 3, "needs_review": 1, ...}``.
        """
        ...
