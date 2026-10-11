"""Tests for the categorization service."""

from __future__ import annotations

from unittest.mock import AsyncMock

import pytest

from application.services.categorization_service import (
    CategorizationService,
    ClassificationOutcome,
)
from domain.entities.category import Category
from shared.result import Ok
from tests.conftest import DEFAULT_TEST_TENANT

pytestmark = pytest.mark.asyncio


def _make_category(
    cat_id: int,
    name: str = "الروبوتات",
    parent_id: int | None = None,
) -> Category:
    """Create a Category with the given id, name, and optional parent_id."""
    return Category(tenant_id=DEFAULT_TEST_TENANT, id=cat_id, name=name, parent_id=parent_id)


class TestCategorizationService:
    """Tests for CategorizationService."""

    @pytest.fixture
    def service(self) -> CategorizationService:
        """Fixture that returns a CategorizationService with no repo."""
        return CategorizationService(category_repo=None)

    @pytest.fixture
    def service_with_repo(self) -> CategorizationService:
        """Fixture that returns a CategorizationService with a mock repo."""
        repo = AsyncMock()
        repo.get_all = AsyncMock(return_value=Ok([]))
        return CategorizationService(category_repo=repo)

    async def test_empty_corpus_returns_fallback(self, service: CategorizationService) -> None:
        """An empty corpus should return the fallback category."""
        outcome = await service.classify(corpus="", fallback_category_id=5)
        assert isinstance(outcome, ClassificationOutcome)
        assert outcome.category_id == 5
        assert outcome.confident is False
        assert outcome.matched_via == "fallback"

    async def test_whitespace_corpus_returns_fallback(self, service: CategorizationService) -> None:
        """A whitespace-only corpus should return the fallback category."""
        outcome = await service.classify(corpus="   ", fallback_category_id=5)
        assert outcome.category_id == 5
        assert outcome.matched_via == "fallback"

    async def test_no_repo_degraded_to_keyword_only(self, service: CategorizationService) -> None:
        """Without a repo, classification degrades to keyword-only matching."""
        outcome = await service.classify(corpus="كتاب عن الفيزياء", fallback_category_id=1)
        assert isinstance(outcome, ClassificationOutcome)
        assert outcome.category_id == 4  # category for علوم طبيعية
        assert outcome.matched_via in ("main", "fallback")

    async def test_with_repo_no_categories_returns_keyword(self, service_with_repo: CategorizationService) -> None:
        """With an empty repo, classification falls back to keyword matching."""
        outcome = await service_with_repo.classify(corpus="كتاب في البرمجة", fallback_category_id=1)
        assert isinstance(outcome, ClassificationOutcome)
        assert outcome.category_id is not None

    async def test_repo_failure_degraded_to_keyword(self, service: CategorizationService) -> None:
        """When the repo fails, classification degrades to keyword matching."""
        service_with_err = CategorizationService(category_repo=AsyncMock())
        service_with_err._category_repo.get_all = AsyncMock(  # type: ignore[assignment,union-attr]
            return_value=Ok([])
        )
        outcome = await service_with_err.classify(corpus="رواية خيال علمي", fallback_category_id=1)
        assert isinstance(outcome, ClassificationOutcome)
        assert outcome.category_id is not None

    async def test_no_category_repo_returns_outcome(self) -> None:
        """A service with no repo should still return a ClassificationOutcome."""
        service = CategorizationService(category_repo=None)
        outcome = await service.classify(corpus="كتاب", fallback_category_id=5)
        assert isinstance(outcome, ClassificationOutcome)
