"""RoleRepo — outbound repository port for the Role aggregate.

BAYAN AUTH MIGRATION — Phase 3
───────────────────────────────
Defines persistence operations for RBAC Role entities.
"""

from __future__ import annotations

from typing import Protocol, runtime_checkable

from domain.entities.role import Role
from shared.errors import AppError
from shared.ids import RoleId, UserId
from shared.result import Result

__all__ = ["RoleRepo"]


@runtime_checkable
class RoleRepo(Protocol):
    """Outbound port: persistence operations for the ``Role`` aggregate."""

    async def get_by_id(self, role_id: RoleId) -> Result[Role, AppError]:
        """Fetch a single ``Role`` by its primary key.

        Returns
        -------
        ``Ok(Role)``
            The fully-hydrated role entity.
        ``Err(AppError)``
            - ``AppError.NOT_FOUND``   — no role with this ID.
            - ``AppError.UNAVAILABLE`` — transient storage failure.
        """
        ...

    async def get_by_slug(self, slug: str) -> Result[Role, AppError]:
        """Fetch a single ``Role`` by its unique slug.

        Returns
        -------
        ``Ok(Role)``
            The fully-hydrated role entity.
        ``Err(AppError)``
            - ``AppError.NOT_FOUND``   — no role with this slug.
            - ``AppError.UNAVAILABLE`` — transient storage failure.
        """
        ...

    async def get_all(self) -> Result[list[Role], AppError]:
        """Return every role in the system.

        Returns
        -------
        ``Ok(None)``
        ``Err(AppError)``
            - ``AppError.CONFLICT``    — slug uniqueness violation.
            - ``AppError.UNAVAILABLE`` — transient storage failure.
        """
        ...

    # ── RBAC helpers ──────────────────────────────────────────────────────

    async def get_user_role_slugs(
        self,
        user_id: UserId,
    ) -> Result[list[str], AppError]:
        """Return all role slugs assigned to *user_id*.

        Returns
        -------
        ``Ok(list[str])``
            Slugs of all roles assigned to the user.  Empty list when
            the user has no explicit roles.
        ``Err(AppError)``
            - ``AppError.UNAVAILABLE`` — transient storage failure.
        """
        ...

    async def get_user_permissions(
        self,
        user_id: UserId,
    ) -> Result[list[str], AppError]:
        """Return all unique permission codes granted to *user_id* via roles.

        Returns
        -------
        ``Ok(list[str])``
            Permission codes (e.g. ``"book.search"``, ``"user.manage"``).
            Empty list when the user has no roles or no role grants
            any permissions.
        ``Err(AppError)``
            - ``AppError.UNAVAILABLE`` — transient storage failure.
        """
        ...

    async def assign_role_to_user(
        self,
        user_id: UserId,
        role_id: RoleId,
    ) -> Result[None, AppError]:
        """Assign a role to a user (idempotent).

        If the role is already assigned, this is a no-op.

        Returns
        -------
        ``Ok(None)``
        ``Err(AppError)``
            - ``AppError.UNAVAILABLE`` — transient storage failure.
        """
        ...

    async def revoke_role_from_user(
        self,
        user_id: UserId,
        role_id: RoleId,
    ) -> Result[None, AppError]:
        """Remove a role from a user.

        If the role is not assigned, this is a no-op.

        Returns
        -------
        ``Ok(None)``
        ``Err(AppError)``
            - ``AppError.UNAVAILABLE`` — transient storage failure.
        """
        ...

    async def get_users_by_role_slug(
        self,
        slug: str,
    ) -> Result[list[UserId], AppError]:
        """Return all user IDs assigned a role with the given slug.

        Returns
        -------
        ``Ok(list[UserId])``
            User IDs of every user assigned this role.  Empty list when
            no user has the role.
        ``Err(AppError)``
            - ``AppError.NOT_FOUND``   — no role exists with this slug.
            - ``AppError.UNAVAILABLE`` — transient storage failure.
        """
        ...

    async def save(self, role: Role) -> Result[None, AppError]:
        """Persist a ``Role`` — insert if new, update if existing.

        Parameters
        ----------
        role:
            The role entity to persist.  The adapter uses ``role.id``
            as the conflict target for upsert.

        Returns
        -------
        ``Ok(None)``
            Row inserted or updated.
        ``Err(AppError)``
            - ``AppError.CONFLICT``    — slug uniqueness violation.
            - ``AppError.UNAVAILABLE`` — transient storage failure.
        """
        ...

    async def seed_role_permissions(
        self,
        role_id: RoleId,
        permission_codes: list[str],
    ) -> Result[None, AppError]:
        """Ensure permission codes exist in the ``permissions`` table and
        link them to the role via ``role_permissions`` (idempotent).

        Parameters
        ----------
        role_id:
            The role to grant permissions to.
        permission_codes:
            Permission code strings (e.g. ``"admin.stats"``, ``"book.upload"``).

        Returns
        -------
        ``Ok(None)``
            All codes exist and are linked.
        ``Err(AppError)``
            - ``AppError.UNAVAILABLE`` — transient storage failure.
        """
        ...
