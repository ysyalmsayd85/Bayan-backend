from __future__ import annotations

import logging

from fastapi import APIRouter, Depends

from application.use_cases.categories.list_categories_uc import (
    CategoryNode,
    ListCategoriesUseCase,
)
from presentation.api.deps_core import get_list_categories_uc, http_error
from presentation.api.tenant_deps import require_tenant_access
from shared.ids import TenantId

logger = logging.getLogger("bayan.api.categories")

router = APIRouter(prefix="/categories", tags=["categories"])


@router.get("")
async def list_categories(
    _: TenantId = Depends(require_tenant_access(allow_anonymous_header=True)),
    uc: ListCategoriesUseCase = Depends(get_list_categories_uc),
) -> list[dict[str, object]]:
    """List all categories enriched with book counts + nested children.

    Backward-compatible: the top-level response is still a flat, ordered
    list of ``{id, name, parent_id}`` — each node now also carries
    ``book_count`` and ``children``.
    """
    result = await uc()
    if result.is_err():
        logger.warning("[API] /categories failed: %s", result.unwrap_err())
        raise http_error(result.unwrap_err())

    categories = result.unwrap().categories
    return [_node_to_dict(node) for node in categories]


def _node_to_dict(node: CategoryNode) -> dict[str, object]:
    return {
        "id": node.id,
        "name": node.name,
        "parent_id": node.parent_id,
        "book_count": node.book_count,
        "children": [_node_to_dict(child) for child in node.children],
    }
