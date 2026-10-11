"""Tests for application/admin/manage_categories_use_case.py."""

from __future__ import annotations

from unittest.mock import AsyncMock

import pytest

from application.admin.manage_categories_use_case import ManageCategoriesUseCase
from domain.entities.category import Category
from shared.ids import UserId
from shared.result import Err, Ok


@pytest.fixture
def category_repo() -> AsyncMock:
    return AsyncMock()


@pytest.fixture
def audit_repo() -> AsyncMock:
    return AsyncMock()


@pytest.fixture
def use_case(category_repo: AsyncMock, audit_repo: AsyncMock) -> ManageCategoriesUseCase:
    return ManageCategoriesUseCase(category_repo, audit_repo)


class TestAddCategory:
    async def test_adds_root_category(
        self, use_case: ManageCategoriesUseCase, category_repo: AsyncMock, audit_repo: AsyncMock
    ) -> None:
        category_repo.get_all.return_value = Ok([])
        category_repo.save.return_value = Ok(None)
        audit_repo.log_event.return_value = Ok(None)

        result = await use_case.add_category(actor_id=UserId("admin"), name="New Root")
        assert result.is_ok()
        cat = result.unwrap().category
        assert cat.name == "New Root"
        assert cat.parent_id is None

    async def test_adds_child_category(
        self, use_case: ManageCategoriesUseCase, category_repo: AsyncMock, audit_repo: AsyncMock
    ) -> None:
        parent = Category(tenant_id="t1", id=1, name="Parent", parent_id=None)
        category_repo.get_all.return_value = Ok([parent])
        category_repo.get_by_id.return_value = Ok(parent)
        category_repo.save.return_value = Ok(None)
        audit_repo.log_event.return_value = Ok(None)

        result = await use_case.add_category(actor_id=UserId("admin"), name="Child", parent_id=1)
        assert result.is_ok()
        cat = result.unwrap().category
        assert cat.name == "Child"
        assert cat.parent_id == 1

    async def test_rejects_empty_name(self, use_case: ManageCategoriesUseCase, category_repo: AsyncMock) -> None:
        result = await use_case.add_category(actor_id=UserId("admin"), name="   ")
        assert result.is_err()
        assert result.unwrap_err().name == "INVALID_INPUT"

    async def test_rejects_invalid_parent(self, use_case: ManageCategoriesUseCase, category_repo: AsyncMock) -> None:
        category_repo.get_by_id.return_value = Err(...)
        result = await use_case.add_category(actor_id=UserId("admin"), name="Child", parent_id=999)
        assert result.is_err()

    async def test_propagates_repo_error_on_get_all(
        self, use_case: ManageCategoriesUseCase, category_repo: AsyncMock
    ) -> None:
        category_repo.get_all.return_value = Err(...)
        result = await use_case.add_category(actor_id=UserId("admin"), name="Book")
        assert result.is_err()

    async def test_propagates_repo_error_on_save(
        self, use_case: ManageCategoriesUseCase, category_repo: AsyncMock, audit_repo: AsyncMock
    ) -> None:
        category_repo.get_all.return_value = Ok([])
        category_repo.save.return_value = Err(...)
        result = await use_case.add_category(actor_id=UserId("admin"), name="Book")
        assert result.is_err()

    async def test_propagates_audit_error(
        self, use_case: ManageCategoriesUseCase, category_repo: AsyncMock, audit_repo: AsyncMock
    ) -> None:
        category_repo.get_all.return_value = Ok([])
        category_repo.save.return_value = Ok(None)
        audit_repo.log_event.return_value = Err(...)
        result = await use_case.add_category(actor_id=UserId("admin"), name="Book")
        assert result.is_err()


class TestUpdateCategory:
    async def test_updates_name_only(
        self, use_case: ManageCategoriesUseCase, category_repo: AsyncMock, audit_repo: AsyncMock
    ) -> None:
        existing = Category(tenant_id="t1", id=1, name="Old", parent_id=None)
        category_repo.get_by_id.return_value = Ok(existing)
        category_repo.save.return_value = Ok(None)
        audit_repo.log_event.return_value = Ok(None)

        result = await use_case.update_category(actor_id=UserId("admin"), category_id=1, new_name="New")
        assert result.is_ok()
        updated = result.unwrap().category
        assert updated.name == "New"
        assert "name" in result.unwrap().changes

    async def test_rejects_empty_name(self, use_case: ManageCategoriesUseCase, category_repo: AsyncMock) -> None:
        existing = Category(tenant_id="t1", id=1, name="Old", parent_id=None)
        category_repo.get_by_id.return_value = Ok(existing)
        result = await use_case.update_category(actor_id=UserId("admin"), category_id=1, new_name="   ")
        assert result.is_err()

    async def test_rejects_noop(self, use_case: ManageCategoriesUseCase, category_repo: AsyncMock) -> None:
        existing = Category(tenant_id="t1", id=1, name="Same", parent_id=None)
        category_repo.get_by_id.return_value = Ok(existing)
        result = await use_case.update_category(actor_id=UserId("admin"), category_id=1, new_name="Same")
        assert result.is_err()

    async def test_returns_not_found(self, use_case: ManageCategoriesUseCase, category_repo: AsyncMock) -> None:
        category_repo.get_by_id.return_value = Err(...)
        result = await use_case.update_category(actor_id=UserId("admin"), category_id=999)
        assert result.is_err()


class TestGetAllCategories:
    async def test_returns_list(self, use_case: ManageCategoriesUseCase, category_repo: AsyncMock) -> None:
        cats = [Category(tenant_id="t1", id=1, name="A", parent_id=None)]
        category_repo.get_all.return_value = Ok(cats)
        result = await use_case.get_all_categories()
        assert result.is_ok()
        assert result.unwrap() == cats

    async def test_propagates_error(self, use_case: ManageCategoriesUseCase, category_repo: AsyncMock) -> None:
        category_repo.get_all.return_value = Err(...)
        result = await use_case.get_all_categories()
        assert result.is_err()


class TestGetCategory:
    async def test_returns_category(self, use_case: ManageCategoriesUseCase, category_repo: AsyncMock) -> None:
        cat = Category(tenant_id="t1", id=1, name="A", parent_id=None)
        category_repo.get_by_id.return_value = Ok(cat)
        result = await use_case.get_category(1)
        assert result.is_ok()
        assert result.unwrap() == cat

    async def test_propagates_error(self, use_case: ManageCategoriesUseCase, category_repo: AsyncMock) -> None:
        category_repo.get_by_id.return_value = Err(...)
        result = await use_case.get_category(999)
        assert result.is_err()
