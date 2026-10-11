"""Unit tests for ListCategoriesUseCase (C3 — tree + counts).

tests/test_list_categories_uc.py
─────────────────────────────────
"""

from __future__ import annotations

from unittest.mock import AsyncMock

from application.ports.repositories.book_repo import BookRepo
from application.ports.repositories.category_repo import CategoryRepo
from application.use_cases.categories.list_categories_uc import ListCategoriesUseCase
from domain.entities.category import Category
from shared.errors import AppError
from shared.ids import CategoryId, TenantId
from shared.result import Err, Ok

TENANT = TenantId("test-tenant")


def _cat(cat_id: int, name: str, parent_id: int | None = None) -> Category:
    return Category(tenant_id=TENANT, id=CategoryId(cat_id), name=name, parent_id=parent_id)


def _use_case(category_repo: CategoryRepo, book_repo: BookRepo) -> ListCategoriesUseCase:
    return ListCategoriesUseCase(category_repo=category_repo, book_repo=book_repo)


async def test_repo_order_preserved_with_counts_and_children() -> None:
    cats = [_cat(1, "أدب"), _cat(2, "روايات", 1), _cat(3, "علوم")]
    category_repo = AsyncMock(spec=CategoryRepo)
    category_repo.get_all = AsyncMock(return_value=Ok(cats))
    book_repo = AsyncMock(spec=BookRepo)
    book_repo.get_category_counts = AsyncMock(return_value=Ok({1: 7, 2: 3}))

    result = await _use_case(category_repo, book_repo)()
    assert result.is_ok()
    nodes = result.unwrap().categories

    assert [n.id for n in nodes] == [1, 2, 3]
    assert nodes[0].book_count == 7
    assert nodes[1].book_count == 3
    assert nodes[2].book_count == 0
    assert [c.id for c in nodes[0].children] == [2]
    assert nodes[1].children == []
    assert nodes[2].children == []


async def test_orphan_child_kept_flat() -> None:
    cats = [_cat(2, "روايات", 999)]
    category_repo = AsyncMock(spec=CategoryRepo)
    category_repo.get_all = AsyncMock(return_value=Ok(cats))
    book_repo = AsyncMock(spec=BookRepo)
    book_repo.get_category_counts = AsyncMock(return_value=Ok({}))

    result = await _use_case(category_repo, book_repo)()
    assert result.is_ok()
    nodes = result.unwrap().categories

    assert len(nodes) == 1
    assert nodes[0].id == 2
    assert nodes[0].parent_id == 999
    assert nodes[0].children == []


async def test_category_repo_error_propagates() -> None:
    category_repo = AsyncMock(spec=CategoryRepo)
    category_repo.get_all = AsyncMock(return_value=Err(AppError.UNAVAILABLE))
    book_repo = AsyncMock(spec=BookRepo)
    book_repo.get_category_counts = AsyncMock(return_value=Ok({}))

    result = await _use_case(category_repo, book_repo)()
    assert result.is_err()
    assert result.unwrap_err() == AppError.UNAVAILABLE


async def test_counts_failure_degrades_to_zero() -> None:
    cats = [_cat(1, "أدب")]
    category_repo = AsyncMock(spec=CategoryRepo)
    category_repo.get_all = AsyncMock(return_value=Ok(cats))
    book_repo = AsyncMock(spec=BookRepo)
    book_repo.get_category_counts = AsyncMock(return_value=Err(AppError.UNAVAILABLE))

    result = await _use_case(category_repo, book_repo)()
    assert result.is_ok()
    nodes = result.unwrap().categories

    assert nodes[0].book_count == 0
