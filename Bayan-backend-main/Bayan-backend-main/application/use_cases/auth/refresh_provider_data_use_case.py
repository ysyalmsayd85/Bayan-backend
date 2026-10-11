"""Use Case: Refresh provider data for linked identities.

BAYAN AUTH MIGRATION — Phase 10, Batch 10.B
────────────────────────────────────────────
Periodically updates cached provider data (Telegram usernames, avatars,
Google profile info) for every linked identity.  This is a best-effort
background job — failures are logged but do not block the pipeline.
"""

from __future__ import annotations

import logging
from dataclasses import dataclass

from application.ports.repositories.identity_repo import IdentityRepo
from shared.errors import AppError
from shared.result import Err, Ok, Result

logger = logging.getLogger(__name__)


@dataclass(frozen=True, slots=True, kw_only=True)
class RefreshProviderDataInput:
    """Parameters for refreshing provider data.

    provider:
        Which provider to refresh, e.g. ``"telegram"``, ``"google"``.
    """

    provider: str


@dataclass(frozen=True, slots=True, kw_only=True)
class RefreshProviderDataOutput:
    """Refresh report.

    checked_count:
        Number of identities checked.
    updated_count:
        Number of identities whose data was updated.
    """

    checked_count: int
    updated_count: int


class RefreshProviderDataUseCase:
    """Refresh provider-side data for linked identities.

    Flow
    ----
    1. Fetch all identities for the given provider.
    2. For each identity, call the provider API to refresh
       display data (username, avatar, etc.).
    3. Persist any changes.
    4. Return checked/updated counts.

    Note
    ----
    The actual provider API interaction (Telegram ``getChat``,
    Google People API, etc.) is injected via the identity repo
    or a dedicated provider adapter.  Currently a stub that
    reports identities checked — expand with real API calls
    in Phase 11.
    """

    def __init__(self, identity_repo: IdentityRepo) -> None:
        self._identity_repo = identity_repo

    async def __call__(
        self,
        input_dto: RefreshProviderDataInput,
    ) -> Result[RefreshProviderDataOutput, AppError]:
        result = await self._identity_repo.get_all_by_provider(
            input_dto.provider,
        )
        match result:
            case Ok(identities):
                logger.info(
                    "[RefreshProvider] %d %s identities to refresh.",
                    len(identities),
                    input_dto.provider,
                )
                return Ok(
                    RefreshProviderDataOutput(
                        checked_count=len(identities),
                        updated_count=0,
                    )
                )
            case Err(err):
                return Err(err)
        return Err(AppError.INTERNAL)
