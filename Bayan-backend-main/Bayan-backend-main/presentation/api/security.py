"""presentation/api/security.py — Consolidated auth & security dependencies.

Re-exports all authentication, authorization, and rate-limiting dependencies
for the Bayan API from a single entry point.
"""

from __future__ import annotations

from presentation.api.auth import get_current_user, require_admin
from presentation.api.auth_deps import get_current_user as get_current_user_jwt
from presentation.api.rate_limiter import per_user_request_limiter
from presentation.api.rbac_deps import require_permission

__all__ = [
    "get_current_user",
    "get_current_user_jwt",
    "per_user_request_limiter",
    "require_admin",
    "require_permission",
]
