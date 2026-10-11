"""infrastructure/database/auth_models.py.

SQLAlchemy ORM models for the Bayan Central Authentication & Identity domain.

BROKEN UP IN Stage 2.3 — now a thin re-export layer.
The actual implementations live in:
  • auth_models_user.py    — UserAccountModel, UserProfileModel, UserIdentityModel, UserPreferencesModel
  • auth_models_session.py — UserSessionModel, LoginEventModel, UserTotpModel, RecoveryCodeModel
  • auth_models_rbac.py    — RoleModel, PermissionModel, RolePermissionModel, UserRoleModel,
                              SavedBookModel, CollectionModel, CollectionBookModel, RecentlyViewModel

All existing ``from infrastructure.database.auth_models import X`` statements
continue to work unchanged.
"""

from __future__ import annotations

__all__ = [
    "CollectionBookModel",
    "CollectionModel",
    "LoginEventModel",
    "PermissionModel",
    "RecentlyViewModel",
    "RecoveryCodeModel",
    "RoleModel",
    "RolePermissionModel",
    "SavedBookModel",
    "UserAccountModel",
    "UserIdentityModel",
    "UserPreferencesModel",
    "UserProfileModel",
    "UserRoleModel",
    "UserSessionModel",
    "UserTotpModel",
]

from infrastructure.database.auth_models_rbac import (
    CollectionBookModel,
    CollectionModel,
    PermissionModel,
    RecentlyViewModel,
    RoleModel,
    RolePermissionModel,
    SavedBookModel,
    UserRoleModel,
)
from infrastructure.database.auth_models_session import (
    LoginEventModel,
    RecoveryCodeModel,
    UserSessionModel,
    UserTotpModel,
)

# Re-export everything from sub-modules for backward compatibility
from infrastructure.database.auth_models_user import (
    UserAccountModel,
    UserIdentityModel,
    UserPreferencesModel,
    UserProfileModel,
)
