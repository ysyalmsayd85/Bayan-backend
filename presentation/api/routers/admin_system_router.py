"""presentation/api/routers/admin_system_router.py.

──────────────────────────────────────────────────────────────────────────────
HTTP router for admin system management endpoints — health, metrics, cache,
jobs, maintenance, and diagnostics.

All endpoints are protected by ``require_admin_any`` (router-level).

STAGE 2.3: Split into 3 focused modules (1725 → 3 × ~300-400 lines):
  - admin_metrics_routes.py    — health, metrics, config, cache, jobs, maintenance,
                                  storage, services, monitoring, reports, stats-overview
  - admin_user_mgmt_routes.py  — admin room, permissions, user presence, queue
  - admin_backup_routes.py     — backup status, create, restore, toggle, download

This file is the slim orchestrator that imports all 3 sub-routers.
"""

from __future__ import annotations

import logging

from fastapi import APIRouter, Depends

from presentation.api.admin_rate_limiter import check_admin_rate_limit
from presentation.api.auth import require_admin_permission
from presentation.api.routers.admin_backup_routes import router as backup_router
from presentation.api.routers.admin_metrics_routes import router as metrics_router
from presentation.api.routers.admin_user_mgmt_routes import router as user_mgmt_router

logger = logging.getLogger("bayan.api.admin_system")

router = APIRouter(
    prefix="/admin/system",
    tags=["admin-system"],
    dependencies=[
        Depends(require_admin_permission("admin.system", "admin.monitoring", "admin.maintenance", "admin.backup", "admin.users")),
        Depends(check_admin_rate_limit),
    ],
)

# Include all sub-routers
router.include_router(metrics_router)
router.include_router(user_mgmt_router)
router.include_router(backup_router)
