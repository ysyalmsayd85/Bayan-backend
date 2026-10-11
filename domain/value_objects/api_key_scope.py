"""ApiKeyScope enumeration for API key permissions.

SAAS TRANSFORMATION — Phase 3, S14
"""

from __future__ import annotations

from enum import StrEnum


class ApiKeyScope(StrEnum):
    BOOKS_READ = "books:read"
    BOOKS_WRITE = "books:write"
    SEARCH = "search"
    REQUESTS = "requests"
    ADMIN = "admin"
