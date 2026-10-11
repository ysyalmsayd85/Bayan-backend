"""Use Case: Permanently purge expired pending-deletion accounts.

BAYAN AUTH MIGRATION — Phase 10, Batch 10.A
────────────────────────────────────────────
Hard-deletes user accounts whose ``PENDING_DELETION`` grace period
(30 days by default) has elapsed.
"""

from __future__ import annotations

import logging
from dataclasses import dataclass

from application.ports.repositories.user_repo import UserRepo
from shared.errors import AppError
from shared.result import Err, Ok, Result

logger = logging.getLogger(__name__)

_DEFAULT_GRACE_PERIOD_DAYS: int = 30


@dataclass(frozen=True, slots=True, kw_only=True)
class PurgeExpiredAccountsInput:
    """Parameters for purging expired accounts.

    older_than_days:
        Accounts whose ``deleted_at`` is older than this many days
        will be purged.  Default 30.
    """

    older_than_days: int = _DEFAULT_GRACE_PERIOD_DAYS


@dataclass(frozen=True, slots=True, kw_only=True)
class PurgeExpiredAccountsOutput:
    """Purge report.

    purged_count:
        Number of accounts that were hard-deleted.
    """

    purged_count: int


class PurgeExpiredAccountsUseCase:
    """Purge user accounts past their deletion grace period.

    Flow
    ----
    1. Query ``UserRepo.get_pending_deletion_users(older_than_days)``.
    2. Hard-delete each expired account via ``UserRepo.delete``.
    3. Return the count of purged accounts.
    """

    def __init__(self, user_repo: UserRepo) -> None:
        self._user_repo = user_repo

    async def __call__(
        self,
        input_dto: PurgeExpiredAccountsInput | None = None,
    ) -> Result[PurgeExpiredAccountsOutput, AppError]:
        params = input_dto or PurgeExpiredAccountsInput()

        result = await self._user_repo.get_pending_deletion_users(
            older_than_days=params.older_than_days,
        )
        if result.is_err():
            return Err(result.unwrap_err())
        users = result.unwrap()

        purged = 0
        for user in users:
            delete_result = await self._user_repo.delete(user.id)
            if delete_result.is_err():
                logger.warning("[PurgeAccounts] Failed to delete user %s: %s", user.id, delete_result.error)
                continue
            purged += 1

        if purged:
            logger.info("[PurgeAccounts] Purged %d expired accounts.", purged)

        return Ok(PurgeExpiredAccountsOutput(purged_count=purged))
