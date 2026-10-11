"""Fixtures that override the parent conftest so unit tests don't need a database."""

from __future__ import annotations

from collections.abc import AsyncGenerator

import pytest_asyncio


@pytest_asyncio.fixture(scope="module")
async def db_pool() -> AsyncGenerator[None, None]:
    """Return a no-op pool for unit test isolation."""
    yield None


@pytest_asyncio.fixture(autouse=True)
async def db_setup() -> AsyncGenerator[None, None]:
    """No-op DB setup for unit tests."""
    yield


# clear_categories is inherited from root conftest (sync, no-op when DB unavailable)
