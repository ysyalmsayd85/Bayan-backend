"""Pydantic boundary models for the Bayan API — isolates wire format from domain entities."""

from presentation.api.schemas.admin import (
    AdminGrantIn,
    AdminRequestOut,
    AdminRequestsListOut,
    AdminRequestUpdateIn,
    AdminRevokeIn,
    AdminUserItemOut,
    AdminUserOut,
    AdminUsersListOut,
    AdminUsersListOut2,
    AuditEventOut,
    AuditLogOut,
    StatsOut,
    StatusMessageOut,
    StatusOut,
)
from presentation.api.schemas.book import BookOut, DownloadOut, SearchOut
from presentation.api.schemas.bulk_upload import (
    IngestItemIn,
    IngestItemsIn,
    IngestJobOut,
    IngestJobsOut,
    UploadUrlResultItemOut,
    UploadUrlsIn,
    UploadUrlsOut,
)
from presentation.api.schemas.request import RequestCreate, RequestListOut, RequestOut

__all__ = [
    "AdminGrantIn",
    "AdminRequestOut",
    "AdminRequestUpdateIn",
    "AdminRequestsListOut",
    "AdminRevokeIn",
    "AdminUserItemOut",
    "AdminUserOut",
    "AdminUsersListOut",
    "AdminUsersListOut2",
    "AuditEventOut",
    "AuditLogOut",
    "BookOut",
    "DownloadOut",
    "IngestItemIn",
    "IngestItemsIn",
    "IngestJobOut",
    "IngestJobsOut",
    "RequestCreate",
    "RequestListOut",
    "RequestOut",
    "SearchOut",
    "StatsOut",
    "StatusMessageOut",
    "StatusOut",
    "UploadUrlResultItemOut",
    "UploadUrlsIn",
    "UploadUrlsOut",
]
