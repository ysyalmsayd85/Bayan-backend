"""List categories as an ordered tree with per-category book counts (C3).

application/use_cases/categories/list_categories_uc.py
────────────────────────────────────────────────────────

Backward compatibility is a hard requirement: existing clients consume a
flat, repo-ordered list of ``{id, name, parent_id}``.  This use case keeps
that exact shape and *adds* two fields per node:

* ``book_count`` — live count of downloadable books (from
  ``BookRepo.get_category_counts``).
* ``children``   — nested sub-categories grouped under each parent (empty
  for leaf nodes).  Parent-child relationships are mirrored into the flat
  list, so ``parent_id`` remains authoritative.

No field is removed and no node is dropped, so the response stays
backward-compatible while enabling tree rendering clients.
"""

from __future__ import annotations

from dataclasses import dataclass, field

from application.ports.repositories.book_repo import BookRepo
from application.ports.repositories.category_repo import CategoryRepo
from domain.entities.category import Category
from shared.errors import AppError
from shared.result import Err, Ok, Result

__all__ = ["CategoryNode", "ListCategoriesOutput", "ListCategoriesUseCase"]


@dataclass
class CategoryNode:
    """A single category enriched with its book count and nested children."""

    id: int
    name: str
    parent_id: int | None
    book_count: int = 0
    children: list[CategoryNode] = field(default_factory=list)


@dataclass(frozen=True)
class ListCategoriesOutput:
    """Flat, repo-ordered category list with nested children + counts."""

    categories: list[CategoryNode] = field(default_factory=list)


class ListCategoriesUseCase:
    """Build the flat enriched category list (C3)."""

    def __init__(
        self,
        category_repo: CategoryRepo,
        book_repo: BookRepo,
    ) -> None:
        self._category_repo = category_repo
        self._book_repo = book_repo

    async def __call__(self) -> Result[ListCategoriesOutput, AppError]:
        cats_result = await self._category_repo.get_all()
        if cats_result.is_err():
            return Err(cats_result.unwrap_err())
        categories: list[Category] = cats_result.unwrap()

        counts_result = await self._book_repo.get_category_counts()
        counts: dict[int, int] = counts_result.unwrap_or({}) if counts_result.is_ok() else {}

        # Fill the flat list in repo order (backward-compatible ordering).
        nodes: list[CategoryNode] = [
            CategoryNode(
                id=c.id,
                name=c.name,
                parent_id=c.parent_id,
                book_count=counts.get(c.id, 0),
            )
            for c in categories
        ]

        # Mirror parent → child relationships for tree-rendering clients.
        by_id: dict[int, CategoryNode] = {n.id: n for n in nodes}
        for node in nodes:
            parent = by_id.get(node.parent_id) if node.parent_id is not None else None
            if parent is not None:
                parent.children.append(node)

        return Ok(ListCategoriesOutput(categories=nodes))
