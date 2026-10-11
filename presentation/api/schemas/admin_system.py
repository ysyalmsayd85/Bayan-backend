"""presentation/api/schemas/admin_system.py — Response schemas for system management endpoints."""

from __future__ import annotations

from pydantic import BaseModel, Field


class ServiceHealthOut(BaseModel):
    name: str
    status: str  # "ok" | "degraded" | "error" | "unknown"
    latency_ms: float | None = None
    message: str | None = None


class SystemHealthOut(BaseModel):
    status: str  # "healthy" | "degraded" | "unhealthy"
    services: list[ServiceHealthOut]
    uptime_seconds: float | None = None
    timestamp: str


class SystemMetricsOut(BaseModel):
    cpu_percent: float | None = None
    memory_used_mb: float | None = None
    memory_total_mb: float | None = None
    memory_percent: float | None = None
    disk_used_gb: float | None = None
    disk_free_gb: float | None = None
    disk_percent: float | None = None
    db_pool_size: int | None = None
    db_pool_checked_in: int | None = None
    db_pool_checked_out: int | None = None
    redis_connected_clients: int | None = None
    redis_used_memory_human: str | None = None
    redis_keyspace_hits: int | None = None
    redis_keyspace_misses: int | None = None
    process_threads: int | None = None
    process_resident_mb: float | None = None


class CacheInfoOut(BaseModel):
    keys_total: int
    memory_used_human: str
    hit_rate: float | None = None
    top_keys: list[dict] = Field(default_factory=list)


class CacheOperationOut(BaseModel):
    success: bool
    message: str
    keys_affected: int | None = None


class BackgroundJobOut(BaseModel):
    id: str
    name: str
    status: str  # "pending" | "running" | "completed" | "failed"
    created_at: str | None = None
    started_at: str | None = None
    completed_at: str | None = None
    duration_ms: int | None = None
    error: str | None = None


class JobStatsOut(BaseModel):
    total: int
    pending: int = 0
    running: int = 0
    completed: int = 0
    failed: int = 0
    by_status: dict[str, int] = Field(default_factory=dict)


class SystemConfigOut(BaseModel):
    app_name: str
    version: str
    environment: str
    storage_backend: str
    database_type: str
    redis_configured: bool
    llm_primary_model: str
    llm_fallback_model: str
    cors_origins_count: int
    rate_limit_enabled: bool
    api_docs_exposed: bool


class AuditStatsOut(BaseModel):
    total_events: int = 0
    events_today: int = 0
    top_actions: list[dict] = Field(default_factory=list)
    recent_admin_actions: list[dict] = Field(default_factory=list)


class IngestionStatsOut(BaseModel):
    total_jobs: int = 0
    pending: int = 0
    processing: int = 0
    completed: int = 0
    failed: int = 0
    needs_review: int = 0


class MaintenanceResultOut(BaseModel):
    success: bool
    message: str
    details: dict | None = None


class ServiceToggleOut(BaseModel):
    name: str
    enabled: bool


class ServiceStatusListOut(BaseModel):
    services: list[ServiceToggleOut] = Field(default_factory=list)


class UserPresenceOut(BaseModel):
    user_id: str
    name: str
    email: str
    is_online: bool
    last_seen: str | None = None
    session_count: int = 0
    ip_address: str | None = None


class UserPresenceStatsOut(BaseModel):
    total_users: int
    online_users: int
    offline_users: int
    active_sessions: int
    users: list[UserPresenceOut]


class QueueStatusOut(BaseModel):
    total_items: int
    queued: int
    processing: int
    fulfilled: int
    failed: int
    recent_items: list[dict]


class AdminPermissionItemOut(BaseModel):
    user_id: str
    name: str
    email: str
    roles: list[dict]
    permissions: list[str]


class AdminPermissionUpdateIn(BaseModel):
    user_id: str
    role_slug: str


class AdminPermissionRevokeIn(BaseModel):
    user_id: str
    role_slug: str


class AdminChangeLogOut(BaseModel):
    changes: list[dict]
    total: int


class SystemStatsOverviewOut(BaseModel):
    total_users: int
    total_books: int
    total_reviews: int
    total_requests: int
    new_users_today: int
    books_added_today: int
    active_sessions: int
    queue_depth: int
    storage_used_gb: float | None = None
    storage_free_gb: float | None = None


class MonitoringRuleOut(BaseModel):
    id: str
    name: str
    metric: str
    threshold: float
    enabled: bool
    last_triggered: str | None = None


class MonitoringRuleIn(BaseModel):
    name: str
    metric: str
    threshold: float
    enabled: bool = True


class ReportConfigOut(BaseModel):
    report_types: list[dict]
    generated_reports: list[dict]


class BackupStatusOut(BaseModel):
    last_backup: str | None = None
    backup_size_mb: float | None = None
    backup_location: str | None = None
    auto_backup_enabled: bool = False
    backup_frequency: str | None = None
    available_backups: list[dict]


class BackupRequestIn(BaseModel):
    backup_name: str | None = None
