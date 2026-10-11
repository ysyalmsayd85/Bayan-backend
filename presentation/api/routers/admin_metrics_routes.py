"""presentation/api/routers/admin_metrics_routes.py.

Thin aggregator that composes the three admin-system sub-routers:
  - admin_system_health      — health, metrics, config, cache
  - admin_system_ops         — jobs, audit, ingestion, maintenance, storage, services, stats overview
  - admin_monitoring_reports — monitoring rules/alerts, reports

Split from a single 825-line file in Stage 2.3.
"""

from __future__ import annotations

from fastapi import APIRouter

from presentation.api.routers.admin_monitoring_reports import router as monitoring_router
from presentation.api.routers.admin_system_health import router as health_router
from presentation.api.routers.admin_system_ops import router as ops_router

router = APIRouter(
    tags=["admin-system"],
)

router.include_router(health_router)
router.include_router(ops_router)
router.include_router(monitoring_router)
