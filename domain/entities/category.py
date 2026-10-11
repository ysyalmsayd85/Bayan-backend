"""Represents one node in the library's category tree.

domain/entities/category.py
Pure domain entity — zero external dependencies.
"""

from __future__ import annotations

from dataclasses import dataclass

from shared.ids import TenantId


@dataclass(frozen=True, slots=True, kw_only=True)
class Category:
    """An immutable snapshot of a single library section / category."""

    tenant_id: TenantId
    id: int
    name: str
    parent_id: int | None

    # ── Domain queries ────────────────────────────────────────

    @property
    def is_root(self) -> bool:
        return self.parent_id is None

    def is_child_of(self, parent: Category) -> bool:
        return self.parent_id == parent.id

    # ── Factories ────────────────────────────────────────────

    @classmethod
    def create_root(cls, *, tenant_id: TenantId, cat_id: int, name: str) -> Category:
        return cls(tenant_id=tenant_id, id=cat_id, name=name, parent_id=None)

    @classmethod
    def create_child(
        cls,
        *,
        tenant_id: TenantId,
        cat_id: int,
        name: str,
        parent_id: int,
    ) -> Category:
        return cls(tenant_id=tenant_id, id=cat_id, name=name, parent_id=parent_id)

    def __repr__(self) -> str:
        parent_info = f"parent={self.parent_id!r}" if self.parent_id is not None else "root"
        return f"Category(id={self.id!r}, name={self.name!r}, {parent_info})"

    def __str__(self) -> str:
        return self.name
