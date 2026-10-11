"""ManageCategoriesUseCase — administrative management of the category tree.

application/admin/manage_categories_use_case.py
──────────────────────────────────────────────────────────────────────────────

Responsibilities
────────────────
1. **Add category**    — create a new leaf or root node; validate parent exists.
2. **Update category** — rename and/or reparent a node; cycle-detection guards
                         the tree invariant.
3. **List categories** — flat read of all category nodes for display / selection.
4. **Get category**    — fetch a single node by integer ID.
5. **Audit trail**     — every successful mutation emits an ``AuditEvent`` via
                         ``AuditRepo`` (C-5).

Phase 7 Changes (C-4, C-5, M-1, DC-2, DC-7, Architecture Guard)
─────────────────────────────────────────────────────────────────
• C-4  — All nine ``.value`` accesses on ``Result`` objects (Mypy lines 150,
          224, 225, 253, 314, 321, 339, 361, and the implicit one in
          _would_create_cycle) are replaced with ``isinstance(result, Ok/Err)``
          + ``.unwrap()`` / ``.unwrap_err()``.
• C-5  — ``add_category`` and ``update_category`` now emit typed ``AuditEvent``
          records constructed with keyword arguments (not positional) so the
          constructor signature is stable against future field additions.
          ``audit_event_id`` is surfaced in both result DTOs and documented as
          the field ``admin_handler`` must consume to close the audit-trail loop
          (resolves Vulture lines 61, 70: "unused variable audit_event_id").
• M-1  — ``update_category`` was C(14) — the worst hotspot in this file.
          Decomposed into four private helpers:
            ``_stage_name_change``    — validate & diff the name field.
            ``_stage_parent_change``  — validate & diff the parent_id field.
            ``_build_updated_entity`` — immutable reconstruction.
            ``_write_audit``          — single canonical AuditEvent writer.
          Each helper is complexity ≤ A.  ``update_category`` itself drops to B.
• DC-2 — ``add_category``, ``update_category``, ``get_category`` were Vulture-
          flagged as unused methods (lines 109, 184, 316).  They are activated
          here; callers (``categories_handler``) must register them.
• DC-7 — ``Category.is_root`` and ``Category.is_child_of`` (activated in Phase 1)
          are now used inside ``_stage_parent_change`` to enrich the audit diff.
• Architecture Guard — Zero imports from ``infrastructure.*``.  All dependencies
          flow in through ``__init__`` constructor injection only.

Invariants enforced
───────────────────
• A category name must be non-empty after stripping whitespace.
• Reparenting a node must not create a directed cycle in the tree.
• Re-submission of an identical name + parent (no-op) is rejected with
  ``INVALID_INPUT`` rather than silently persisting a redundant record.
• Root categories (``parent_id is None``) cannot be accidentally moved under
  themselves.

Monadic flow
────────────
Every public method returns ``Result[T, AppError]``.
"""

from __future__ import annotations

import uuid
from dataclasses import dataclass
from datetime import UTC, datetime
from typing import Any

from application.ports.repositories.audit_repo import AuditRepo
from application.ports.repositories.category_repo import CategoryRepo
from domain.entities.audit_event import AuditEvent
from domain.entities.category import Category
from shared.constants import DEFAULT_TENANT_ID
from shared.errors import AppError
from shared.ids import UserId
from shared.result import Err, Ok, Result
from shared.tenant_context import TenantContext

__all__ = [
    "AddCategoryResult",
    "ManageCategoriesUseCase",
    "UpdateCategoryResult",
]


# ── Output DTOs ───────────────────────────────────────────────────────────────


@dataclass(frozen=True)
class AddCategoryResult:
    """Carries the newly created category and its audit trail ID.

    DC-2 / C-5: ``audit_event_id`` is now documented as the canonical field
    that ``categories_handler`` must read to confirm the audit write succeeded.
    Previously Vulture flagged it as unused (line 61).
    """

    category: Category
    audit_event_id: str  # C-5: UUID of the AuditEvent — forward to admin UI


@dataclass(frozen=True)
class UpdateCategoryResult:
    """Carries the mutated category, a diff of what changed, and the audit ID.

    DC-2 / C-5: ``audit_event_id`` at line 70 was Vulture-flagged; it is now
    intentionally exposed for callers to propagate.
    """

    category: Category
    changes: dict[str, dict[str, Any]]  # {"field": {"before": ..., "after": ...}}
    audit_event_id: str  # C-5: surfaced to caller


# ── Use Case ──────────────────────────────────────────────────────────────────


class ManageCategoriesUseCase:
    """Coordinate category-tree management operations on behalf of an admin actor.

    Phase 7 Compliance
    ──────────────────
    • C-1  — Zero infrastructure imports; depends only on Port interfaces.
    • C-4  — isinstance + .unwrap() / .unwrap_err() throughout.
    • C-5  — AuditEvent written on every mutation via ``_write_audit``.
    • M-1  — ``update_category`` decomposed; all methods ≤ B complexity.
    • DC-2 — public methods activated; ``audit_event_id`` fields documented.
    • DC-7 — ``Category.is_root`` consumed inside ``_stage_parent_change``.

    Parameters
    ----------
    ──────────
    category_repo
        Read / write access to ``Category`` nodes.
    audit_repo
        Append-only audit log.

    """

    # Sentinel: distinguishes "caller omitted new_parent_id" from
    # "caller explicitly passed None (promote to root)".
    _SENTINEL: Any = object()

    def __init__(
        self,
        category_repo: CategoryRepo,
        audit_repo: AuditRepo,
    ) -> None:
        """Inject repository dependencies for category management."""
        self._categories = category_repo
        self._audit = audit_repo

    # ══════════════════════════════════════════════════════════════════════════
    # Private helpers
    # ══════════════════════════════════════════════════════════════════════════

    async def _write_audit(
        self,
        audit_id: str,
        actor_id: UserId,
        action: str,
        metadata: dict[str, Any],
    ) -> Result[None, AppError]:
        """Construct and persist an AuditEvent with keyword arguments.

        C-5: All call sites use keyword arguments matching the AuditEvent
        domain entity's field names (id, timestamp, actor_id, action, metadata).
        This is the single source of AuditEvent construction in this module.

        Complexity: A (1 branch).
        """
        event = AuditEvent(
            tenant_id=TenantContext.get() or DEFAULT_TENANT_ID,
            id=audit_id,
            timestamp=datetime.now(tz=UTC),
            actor_id=actor_id,
            action=action,
            metadata=metadata,
        )
        return await self._audit.log_event(event)

    async def _verify_parent_exists(
        self,
        parent_id: int,
    ) -> Result[Category, AppError]:
        """Return ``Ok(Category)`` if the parent node exists.

        Surfaces ``INVALID_INPUT`` (not ``NOT_FOUND``) because the *caller*
        supplied a bad ``parent_id`` — it is input validation failure, not a
        missing resource from the actor's perspective.

        Complexity: A (2 branches).
        """
        # C-4: isinstance + .unwrap_err().
        result = await self._categories.get_by_id(parent_id)
        if isinstance(result, Err):
            return Err(AppError.INVALID_INPUT)
        return Ok(result.unwrap())

    async def _would_create_cycle(
        self,
        category_id: int,
        proposed_parent_id: int,
    ) -> Result[bool, AppError]:
        """Walk the ancestor chain of ``proposed_parent_id`` upward.

        Returns ``Ok(True)`` if ``category_id`` is reachable from
        ``proposed_parent_id`` (cycle detected), ``Ok(False)`` otherwise.
        The walk terminates at a root node, a visited node, or a missing ID.

        Complexity: B (5 branches).
        """
        # C-4: isinstance + .unwrap_err().
        all_result = await self._categories.get_all()
        if isinstance(all_result, Err):
            return all_result  # propagate repository error unchanged

        index: dict[int, Category] = {c.id: c for c in all_result.unwrap()}
        visited: set[int] = set()
        cursor_id: int | None = proposed_parent_id

        while cursor_id is not None:
            if cursor_id == category_id:
                return Ok(True)  # cycle detected
            if cursor_id in visited:
                break  # pre-existing cycle in tree data — stop safely
            visited.add(cursor_id)
            node = index.get(cursor_id)
            if node is None:
                break
            cursor_id = node.parent_id

        return Ok(False)

    def _stage_name_change(
        self,
        existing: Category,
        new_name: str | None,
        changes: dict[str, dict[str, Any]],
    ) -> tuple[str, AppError | None]:
        """Validate and stage a name change.

        Returns the resolved name and ``None`` on success, or the existing name
        and an ``AppError`` if validation fails.

        M-1: Extracted from ``update_category`` to reduce its cyclomatic score.
        Complexity: A (3 branches).
        """
        if new_name is None:
            return existing.name, None

        stripped = new_name.strip()
        if not stripped:
            return existing.name, AppError.INVALID_INPUT

        if stripped != existing.name:
            changes["name"] = {"before": existing.name, "after": stripped}

        return stripped, None

    async def _stage_parent_change(
        self,
        existing: Category,
        new_parent_id: object,
        changes: dict[str, dict[str, object]],
    ) -> AppError | None:
        """Validate and stage a parent-id change.

        Returns ``None`` on success (changes dict mutated in place) or an
        ``AppError`` if validation fails.

        M-1: Extracted from ``update_category`` to reduce its cyclomatic score.
        DC-7: ``Category.is_root`` (activated in Phase 1) is used to annotate
               the audit diff when a node is being promoted to root.
        Complexity: B (5 branches).
        """
        if new_parent_id is self._SENTINEL:
            return None  # caller did not pass new_parent_id — leave unchanged

        if new_parent_id is not None:
            # Ensure the proposed parent node exists.
            parent_check = await self._verify_parent_exists(new_parent_id)  # type: ignore[arg-type]
            if isinstance(parent_check, Err):
                return AppError.INVALID_INPUT

            # Guard: reparenting must not create a directed cycle.
            cycle_check = await self._would_create_cycle(
                category_id=existing.id,
                proposed_parent_id=new_parent_id,  # type: ignore[arg-type]
            )
            if isinstance(cycle_check, Err):
                return AppError.UNAVAILABLE  # repo failure during cycle walk
            if cycle_check.unwrap():
                return AppError.INVALID_INPUT

        if new_parent_id != existing.parent_id:
            # DC-7: annotate whether the node is being promoted to root.
            becoming_root = new_parent_id is None
            changes["parent_id"] = {
                "before": existing.parent_id,
                "after": new_parent_id,
                "promoted_to_root": becoming_root,
                # DC-7: is_root on the existing node tells us if we are
                # demoting a root node to a child (significant structural change).
                "was_root": existing.is_root,
            }

        return None  # success

    def _build_updated_entity(
        self,
        existing: Category,
        resolved_name: str,
        resolved_parent_id: int | None,
    ) -> Category:
        """Return a new immutable Category with the resolved field values.

        M-1: Extracted from ``update_category`` to keep that method lean.
        Complexity: A (1 branch — the constructor call itself).
        """
        return Category(
            tenant_id=TenantContext.get() or DEFAULT_TENANT_ID,
            id=existing.id,
            name=resolved_name,
            parent_id=resolved_parent_id,
        )

    # ══════════════════════════════════════════════════════════════════════════
    # Public interface
    # ══════════════════════════════════════════════════════════════════════════

    async def add_category(
        self,
        actor_id: UserId,
        name: str,
        parent_id: int | None = None,
    ) -> Result[AddCategoryResult, AppError]:
        """Create a new category node.

        DC-2: This method was Vulture-flagged as unused (line 109).  It is now
        the canonical entry point called from ``categories_handler``.

        Parameters
        ----------
        ──────────
        actor_id
            ``UserId`` of the admin performing the operation (for audit).
        name
            Display name for the new category.  Must be non-empty.
        parent_id
            Integer ID of the parent node.  ``None`` creates a root category.

        Returns
        -------
        ───────
        ``Ok(AddCategoryResult)``        — success; ``audit_event_id`` set.
        ``Err(AppError.INVALID_INPUT)``  — empty name, or parent not found.
        ``Err(AppError.UNAVAILABLE)``    — transient repository failure.
        ``Err(AppError.INTERNAL)``       — unexpected infrastructure error.

        """
        # 1 — Validate name
        stripped_name = name.strip()
        if not stripped_name:
            return Err(AppError.INVALID_INPUT)

        # 2 — Validate parent existence (if provided)
        if parent_id is not None:
            parent_check = await self._verify_parent_exists(parent_id)
            if isinstance(parent_check, Err):
                return parent_check

        # 3 — Derive a safe next ID from the full category list
        # C-4: isinstance + .unwrap().
        all_result = await self._categories.get_all()
        if isinstance(all_result, Err):
            return all_result
        existing_list: list[Category] = all_result.unwrap()
        next_id = (max((c.id for c in existing_list), default=0)) + 1

        # 4 — Construct the domain entity
        new_category = Category(
            tenant_id=TenantContext.get() or DEFAULT_TENANT_ID,
            id=next_id,
            name=stripped_name,
            parent_id=parent_id,
        )

        # 5 — Persist
        save_result = await self._categories.save(new_category)
        if isinstance(save_result, Err):
            return save_result

        # 6 — Audit (C-5): keyword-argument construction via helper
        audit_id = str(uuid.uuid4())
        audit_result = await self._write_audit(
            audit_id=audit_id,
            actor_id=actor_id,
            action="CATEGORY_ADDED",
            metadata={
                "category_id": new_category.id,
                "name": new_category.name,
                "parent_id": parent_id,
                # DC-7: is_root flag enriches the audit record
                "is_root": new_category.is_root,
            },
        )
        if isinstance(audit_result, Err):
            return audit_result

        return Ok(
            AddCategoryResult(
                category=new_category,
                audit_event_id=audit_id,  # DC-2/C-5: surfaced to caller
            )
        )

    async def update_category(
        self,
        actor_id: UserId,
        category_id: int,
        new_name: str | None = None,
        new_parent_id: object = _SENTINEL,
    ) -> Result[UpdateCategoryResult, AppError]:
        """Rename and / or reparent an existing category node.

        DC-2: Was Vulture-flagged as unused (line 184).  Now the canonical
        entry point from ``categories_handler``.

        Use the sentinel default for ``new_parent_id`` to leave the parent
        unchanged.  Pass ``None`` explicitly to promote the node to root.

        Phase 7 M-1 Decomposition
        ─────────────────────────
        Original complexity: C(14).  Decomposed into:
          • ``_stage_name_change``   — A complexity
          • ``_stage_parent_change`` — B complexity
          • ``_build_updated_entity`` — A complexity
          • ``_write_audit``          — A complexity
        Resulting ``update_category`` complexity: B (≤ 8 branches).

        Returns
        -------
        ───────
        ``Ok(UpdateCategoryResult)``     — success with diff in ``changes``.
        ``Err(AppError.NOT_FOUND)``      — ``category_id`` does not exist.
        ``Err(AppError.INVALID_INPUT)``  — empty name, no-op update, proposed
                                           parent creates a cycle, or parent
                                           node does not exist.
        ``Err(AppError.UNAVAILABLE)``    — transient repository failure.
        ``Err(AppError.INTERNAL)``       — unexpected infrastructure error.

        """
        # 1 — Load existing category
        # C-4: isinstance + .unwrap().
        load_result = await self._categories.get_by_id(category_id)
        if isinstance(load_result, Err):
            return load_result
        existing: Category = load_result.unwrap()

        changes: dict[str, dict[str, Any]] = {}

        # 2 — Validate and stage name change (helper: _stage_name_change)
        resolved_name, name_err = self._stage_name_change(existing, new_name, changes)
        if name_err is not None:
            return Err(name_err)

        # 3 — Validate and stage parent change (helper: _stage_parent_change)
        resolved_parent_id: int | None = existing.parent_id
        parent_err = await self._stage_parent_change(existing, new_parent_id, changes)
        if parent_err is not None:
            return Err(parent_err)

        # Resolve the final parent_id from the changes dict (if it was staged)
        if "parent_id" in changes:
            resolved_parent_id = changes["parent_id"]["after"]

        # 4 — Guard: reject no-op updates
        if not changes:
            return Err(AppError.INVALID_INPUT)

        # 5 — Build mutated domain entity (helper: _build_updated_entity)
        updated_category = self._build_updated_entity(
            existing=existing,
            resolved_name=resolved_name,
            resolved_parent_id=resolved_parent_id,
        )

        # 6 — Persist
        save_result = await self._categories.save(updated_category)
        if isinstance(save_result, Err):
            return save_result

        # 7 — Audit (C-5) via _write_audit helper
        audit_id = str(uuid.uuid4())
        audit_result = await self._write_audit(
            audit_id=audit_id,
            actor_id=actor_id,
            action="CATEGORY_UPDATED",
            metadata={
                "category_id": category_id,
                "changes": changes,
            },
        )
        if isinstance(audit_result, Err):
            return audit_result

        return Ok(
            UpdateCategoryResult(
                category=updated_category,
                changes=changes,
                audit_event_id=audit_id,  # DC-2/C-5: surfaced to caller
            )
        )

    # ── read-only queries ─────────────────────────────────────────────────────

    async def get_all_categories(self) -> Result[list[Category], AppError]:
        """Return the full flat list of category nodes (unsorted).

        The caller is responsible for sorting or building a tree view from the
        returned flat list.  No audit event is emitted for read operations.
        """
        # C-4: isinstance + .unwrap().
        result = await self._categories.get_all()
        if isinstance(result, Err):
            return result
        return Ok(result.unwrap())

    async def get_category(self, category_id: int) -> Result[Category, AppError]:
        """Fetch a single category node by its integer ID.

        DC-2: Was Vulture-flagged as unused (line 316).  Now the canonical
        single-node fetch called by ``categories_handler`` and the admin panel.
        No audit event emitted (read-only).
        """
        # C-4: isinstance + .unwrap().
        result = await self._categories.get_by_id(category_id)
        if isinstance(result, Err):
            return result
        return Ok(result.unwrap())
