"""Outbound Port — Category Repository.

application/ports/repositories/category_repo.py
──────────────────────────────────────────────────────────────────────────────

Defines the *pure interface* that any Category persistence adapter must
satisfy.  No SQL, no psycopg2, no ORM, no file-I/O — only the contract.

Adapters live in ``infrastructure/adapters/`` and map between the
``Category`` domain entity and whatever storage backend holds the category
tree (PostgreSQL table, SQLite, read-only YAML fixture, etc.).

Phase 3 cleanup
───────────────
Removed unused ``Optional`` import (Roadmap Low-priority cleanup, audit
report line 46).

Domain entity reference
───────────────────────
``Category`` (``domain.entities.category``)
  • ``id: int``                    — stable integer primary key (``cat_id``)
  • ``name: str``                  — human-readable display label
  • ``parent_id: int | None``      — ``None`` for root nodes; parent's
                                     ``id`` for child nodes (adjacency-list
                                     tree)

Architectural notes
───────────────────
Category data is **largely static** in production — the tree is seeded
once and mutated only by an admin-level operation.  This shapes the access
patterns exposed by this port:

  * ``get_all`` is the primary read path.  Use-cases and the categorisation
    service load the full tree and traverse it in memory — issuing N
    queries for N nodes is an anti-pattern here.
  * ``get_by_id`` exists for single-node lookups (e.g. validating a
    ``category_id`` supplied by a user).
  * ``save`` handles both INSERT and UPDATE (rename, re-parent).
    Hard-delete is intentionally absent; categories are deactivated or
    reorganised, never deleted, to preserve referential integrity with
    ``books.category_id``.

Adapters MAY layer a short-lived cache (e.g. 60 s TTL) in front of the
database.  Cache invalidation must occur automatically on every ``save``
call.
"""

from __future__ import annotations

from typing import Protocol, runtime_checkable

from domain.entities.category import Category
from shared.errors import AppError
from shared.result import Result

__all__ = ["CategoryRepo"]


@runtime_checkable
class CategoryRepo(Protocol):
    """Outbound port for ``Category`` aggregate persistence.

    Implementations
    ───────────────
    ``infrastructure.adapters.postgres_category_repo.PostgresCategoryRepo``
        Reads/writes a ``categories`` table; maintains an in-process cache
        warmed on first ``get_all`` and invalidated on ``save``.

    ``tests.fakes.fake_category_repo.FakeCategoryRepo``
        In-memory ``dict[int, Category]`` store; zero I/O, fully
        deterministic.
    """

    # ──────────────────────────────────────────────────────────────────────
    # Read
    # ──────────────────────────────────────────────────────────────────────

    async def get_all(self) -> Result[list[Category], AppError]:
        """Return every category node in the library tree.

        This is the canonical read path for use-cases that need to traverse
        or display the full category hierarchy (e.g. building an inline
        keyboard, running ``auto_categorize``, or rendering the admin tree
        view).  Loading the complete tree in a single call — rather than
        issuing recursive per-node queries — is the intended usage pattern
        given the small, stable size of the corpus.

        Returns
        -------
        ───────
        ``Ok(list[Category])``
            All ``Category`` nodes, in **no guaranteed order**.  Callers
            that need tree order (depth-first, breadth-first, alphabetical)
            must sort / build the tree in the use-case layer.

            An empty list is a valid ``Ok([])`` response only in a freshly
            seeded or empty system.

        ``Err(AppError)``
            - ``AppError.UNAVAILABLE`` — transient storage failure.
            - ``AppError.INTERNAL``    — unexpected, non-retryable failure.

        Notes
        -----
        ─────
        Tree reconstruction:
          The caller receives a flat list and is responsible for
          reconstructing parent–child relationships using ``Category.id``
          and ``Category.parent_id``.

        Caching:
          Adapters MAY serve this call from a cache.  TTL and invalidation
          strategy must be documented on the adapter, not here.

        """
        ...

    async def get_by_id(
        self,
        category_id: int,
    ) -> Result[Category, AppError]:
        """Retrieve the single ``Category`` node identified by *category_id*.

        Parameters
        ----------
        ──────────
        category_id:
            Integer primary key of the target category.

        Returns
        -------
        ───────
        ``Ok(Category)``
            The matching node, fully hydrated.

        ``Err(AppError)``
            - ``AppError.NOT_FOUND``   — no row exists with *category_id*.
            - ``AppError.UNAVAILABLE`` — transient storage failure.
            - ``AppError.INTERNAL``    — unexpected, non-retryable failure.

        Notes
        -----
        ─────
        Primary use-cases:
          * Validating a ``category_id`` supplied by a user before
            committing a ``Book`` record.
          * Fetching a single node for display after a user selects a
            category from an inline keyboard.

        Adapters backed by a warm ``get_all`` cache may implement this as a
        cache-lookup before falling back to a direct query; the behaviour
        is transparent to callers.

        """
        ...

    # ──────────────────────────────────────────────────────────────────────
    # Write
    # ──────────────────────────────────────────────────────────────────────

    async def save(
        self,
        category: Category,
    ) -> Result[None, AppError]:
        """Persist *category*, inserting a new node or updating an existing one.

        This is the single write path for the ``Category`` aggregate.
        Both node creation and mutations (rename, re-parent) flow through
        this method.

        Parameters
        ----------
        ──────────
        category:
            The ``Category`` entity to persist.  ``category.id`` is the
            natural primary key and upsert conflict target.

        Returns
        -------
        ───────
        ``Ok(None)``
            Node inserted or updated successfully.

        ``Err(AppError)``
            - ``AppError.INVALID_INPUT`` — ``category.parent_id`` references
              a non-existent parent (FK violation), or required field
              missing.
            - ``AppError.CONFLICT``      — sibling with same name already
              exists (if the adapter enforces
              ``UNIQUE(parent_id, name)``).
            - ``AppError.UNAVAILABLE``   — transient storage failure.
            - ``AppError.INTERNAL``      — unexpected, non-retryable failure.

        Notes
        -----
        ─────
        Upsert semantics:
          Adapters MUST use ``INSERT … ON CONFLICT (id) DO UPDATE SET …``
          (or equivalent) to make this call idempotent on ``category.id``.

        Hard-delete is intentionally absent:
          Removing a category referenced by existing ``Book`` records
          would violate referential integrity.  Removal is a multi-step
          domain operation (re-assign books → remove node) belonging in a
          dedicated use-case.

        Cache invalidation:
          Adapters that cache ``get_all`` results must invalidate or
          refresh the cache synchronously within this call.

        """
        ...
