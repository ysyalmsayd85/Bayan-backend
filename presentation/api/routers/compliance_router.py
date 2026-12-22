"""Compliance API router — content reports + self-publishing (Phase 7)."""

from __future__ import annotations

import logging

from fastapi import APIRouter, Depends

from application.use_cases.compliance.list_content_reports_uc import (
    ListContentReportsInput,
    ListContentReportsUseCase,
)
from application.use_cases.compliance.list_my_reports_uc import (
    ListMyReportsInput,
    ListMyReportsUseCase,
)
from application.use_cases.compliance.list_my_submissions_uc import (
    ListMySubmissionsInput,
    ListMySubmissionsUseCase,
)
from application.use_cases.compliance.list_pending_submissions_uc import (
    ListPendingSubmissionsInput,
    ListPendingSubmissionsUseCase,
)
from application.use_cases.compliance.report_content_uc import (
    ReportContentInput,
    ReportContentUseCase,
)
from application.use_cases.compliance.report_review_uc import (
    ReportReviewInput,
    ReportReviewUseCase,
)
from application.use_cases.compliance.resolve_content_report_uc import (
    ResolveContentReportInput,
    ResolveContentReportUseCase,
)
from application.use_cases.compliance.review_submission_uc import (
    ReviewSubmissionInput,
    ReviewSubmissionUseCase,
)
from application.use_cases.compliance.submit_book_uc import (
    SubmitBookInput,
    SubmitBookUseCase,
)
from application.use_cases.generate_upload_urls_use_case import (
    GenerateUploadUrlsInput,
    GenerateUploadUrlsUseCase,
    UploadUrlFileItem,
)
from config.settings import get_settings
from presentation.api.admin_rate_limiter import check_admin_rate_limit
from presentation.api.auth import require_admin_permission
from presentation.api.auth_deps import get_current_user
from presentation.api.dependencies import (
    get_generate_upload_urls_uc,
    get_list_content_reports_uc,
    get_list_my_reports_uc,
    get_list_my_submissions_uc,
    get_list_pending_submissions_uc,
    get_report_content_uc,
    get_report_review_uc,
    get_resolve_content_report_uc,
    get_review_submission_uc,
    get_submit_book_uc,
    http_error,
)
from presentation.api.schemas.compliance_schema import (
    ContentReportOut,
    ListContentReportsOut,
    ListMyReportsOut,
    ListSubmissionsOut,
    ReportContentIn,
    ReportReviewIn,
    ResolveReportIn,
    ReviewSubmissionIn,
    SelfPubSubmissionOut,
    SubmitBookIn,
    UploadUrlRequestIn,
    UploadUrlResultOut,
    UploadUrlsResponseOut,
)
from shared.errors import AppError
from shared.ids import UserId
from shared.pagination import clamp_limit, clamp_offset

logger = logging.getLogger("bayan.api.compliance")

# ── User-facing: report content (7.3) ────────────────────────────────────
report_router = APIRouter(prefix="/books", tags=["compliance"])


@report_router.post("/{book_id}/report", response_model=ContentReportOut, status_code=201)
async def report_content(
    book_id: int,
    body: ReportContentIn,
    current_user: UserId = Depends(get_current_user),
    uc: ReportContentUseCase = Depends(get_report_content_uc),
) -> ContentReportOut:
    result = await uc(
        ReportContentInput(
            book_id=book_id,
            reporter_id=str(current_user),
            reason=body.reason,
            description=body.description,
        )
    )
    if result.is_err():
        raise http_error(result.unwrap_err())
    r = result.unwrap().report
    return ContentReportOut(
        id=r.id,
        book_id=r.book_id,
        reporter_id=r.reporter_id,
        reason=r.reason,
        description=r.description,
        status=r.status,
        created_at=r.created_at,
        target_type=r.target_type,
        target_id=r.target_id,
    )


# ── User-facing: report a review (Phase 1.2) ────────────────────────────
review_report_router = APIRouter(prefix="/reviews", tags=["compliance"])


@review_report_router.post("/{review_id}/report", response_model=ContentReportOut, status_code=201)
async def report_review(
    review_id: str,
    body: ReportReviewIn,
    current_user: UserId = Depends(get_current_user),
    uc: ReportReviewUseCase = Depends(get_report_review_uc),
) -> ContentReportOut:
    result = await uc(
        ReportReviewInput(
            review_id=review_id,
            reporter_id=str(current_user),
            reason=body.reason,
            description=body.description,
        )
    )
    if result.is_err():
        raise http_error(result.unwrap_err())
    r = result.unwrap().report
    return ContentReportOut(
        id=r.id,
        book_id=r.book_id,
        reporter_id=r.reporter_id,
        reason=r.reason,
        description=r.description,
        status=r.status,
        created_at=r.created_at,
        target_type=r.target_type,
        target_id=r.target_id,
    )


# ── User-facing: self-publishing (7.2) ───────────────────────────────────
selfpub_router = APIRouter(prefix="/library", tags=["self-publishing"])


@selfpub_router.post("/upload-url", response_model=UploadUrlsResponseOut)
async def generate_upload_url(
    body: UploadUrlRequestIn,
    current_user: UserId = Depends(get_current_user),
    uc: GenerateUploadUrlsUseCase = Depends(get_generate_upload_urls_uc),
) -> UploadUrlsResponseOut:
    """Generate presigned upload URLs for self-publishing (max 1 file)."""
    settings = get_settings()
    max_files = 1
    max_size_mb = settings.BULK_UPLOAD_MAX_SIZE_MB

    if len(body.files) > max_files:
        raise http_error(
            AppError.INVALID_INPUT,
            detail=f"Maximum {max_files} file per request.",
        )

    input_dto = GenerateUploadUrlsInput(
        files=tuple(
            UploadUrlFileItem(
                filename=f.filename,
                size_bytes=f.size_bytes,
                content_type=f.content_type,
            )
            for f in body.files
        ),
        max_files=max_files,
        max_size_mb=max_size_mb,
        max_archive_size_gb=0,
    )

    result = await uc(input_dto)
    if result.is_err():
        raise http_error(result.unwrap_err())

    output = result.unwrap()
    return UploadUrlsResponseOut(
        items=[
            UploadUrlResultOut(
                filename=item.filename,
                object_key=item.object_key,
                upload_url=item.upload_url,
                error=item.error,
            )
            for item in output.items
        ]
    )


# ── User-facing: list my reports (Phase 1.3) ──────────────────────────────
my_reports_router = APIRouter(prefix="/reports", tags=["compliance"])


@my_reports_router.get("", response_model=ListMyReportsOut)
async def list_my_reports(
    page: int = 1,
    page_size: int = 20,
    current_user: UserId = Depends(get_current_user),
    uc: ListMyReportsUseCase = Depends(get_list_my_reports_uc),
) -> ListMyReportsOut:
    offset = (max(1, page) - 1) * clamp_limit(page_size, default=20)
    result = await uc(
        ListMyReportsInput(
            user_id=current_user,
            limit=clamp_limit(page_size, default=20),
            offset=offset,
        )
    )
    if result.is_err():
        raise http_error(result.unwrap_err())
    reports = result.unwrap().reports
    return ListMyReportsOut(
        results=[
            ContentReportOut(
                id=r.id,
                book_id=r.book_id,
                reporter_id=r.reporter_id,
                reason=r.reason,
                description=r.description,
                status=r.status,
                created_at=r.created_at,
                target_type=r.target_type,
                target_id=r.target_id,
            )
            for r in reports
        ],
        total=len(reports),
    )


@selfpub_router.post("/submit", response_model=SelfPubSubmissionOut, status_code=201)
async def submit_book(
    body: SubmitBookIn,
    current_user: UserId = Depends(get_current_user),
    uc: SubmitBookUseCase = Depends(get_submit_book_uc),
) -> SelfPubSubmissionOut:
    result = await uc(
        SubmitBookInput(
            user_id=current_user,
            title=body.title,
            author=body.author,
            description=body.description,
            tags=body.tags,
            category_id=body.category_id,
            file_url=body.file_url,
            file_size_mb=body.file_size_mb,
            license_type=body.license_type,
            license_url=body.license_url,
        )
    )
    if result.is_err():
        raise http_error(result.unwrap_err())
    s = result.unwrap().submission
    return SelfPubSubmissionOut(
        id=s.id,
        title=s.title,
        author=s.author,
        description=s.description,
        tags=s.tags,
        category_id=s.category_id,
        file_url=s.file_url,
        file_size_mb=s.file_size_mb,
        license_type=s.license_type,
        license_url=s.license_url,
        status=s.status,
        created_at=s.created_at,
    )


@selfpub_router.get("/submissions", response_model=ListSubmissionsOut)
async def list_my_submissions(
    limit: int = 50,
    offset: int = 0,
    current_user: UserId = Depends(get_current_user),
    uc: ListMySubmissionsUseCase = Depends(get_list_my_submissions_uc),
) -> ListSubmissionsOut:
    result = await uc(
        ListMySubmissionsInput(
            user_id=current_user,
            limit=clamp_limit(limit),
            offset=clamp_offset(offset),
        )
    )
    if result.is_err():
        raise http_error(result.unwrap_err())
    return ListSubmissionsOut(
        submissions=[
            SelfPubSubmissionOut(
                id=s.id,
                title=s.title,
                author=s.author,
                status=s.status,
                review_note=s.review_note,
                book_id=s.book_id,
                created_at=s.created_at,
                reviewed_at=s.reviewed_at,
            )
            for s in result.unwrap().submissions
        ]
    )


# ── Admin: content reports queue (7.3) ───────────────────────────────────
admin_report_router = APIRouter(
    prefix="/admin/content-reports",
    tags=["admin-compliance"],
    dependencies=[Depends(check_admin_rate_limit)],
)


@admin_report_router.get("", response_model=ListContentReportsOut)
async def list_content_reports(
    limit: int = 50,
    offset: int = 0,
    _admin: None = Depends(require_admin_permission("admin.requests", "book.fulfill")),
    uc: ListContentReportsUseCase = Depends(get_list_content_reports_uc),
) -> ListContentReportsOut:
    result = await uc(ListContentReportsInput(limit=clamp_limit(limit), offset=clamp_offset(offset)))
    if result.is_err():
        raise http_error(result.unwrap_err())
    return ListContentReportsOut(
        reports=[
            ContentReportOut(
                id=r.id,
                book_id=r.book_id,
                reporter_id=r.reporter_id,
                reason=r.reason,
                description=r.description,
                status=r.status,
                resolved_by=r.resolved_by,
                resolution_note=r.resolution_note,
                created_at=r.created_at,
                resolved_at=r.resolved_at,
            )
            for r in result.unwrap().reports
        ]
    )


@admin_report_router.post("/{report_id}/resolve", response_model=ContentReportOut)
async def resolve_content_report(
    report_id: str,
    body: ResolveReportIn,
    _admin: None = Depends(require_admin_permission("admin.requests", "book.fulfill")),
    uc: ResolveContentReportUseCase = Depends(get_resolve_content_report_uc),
) -> ContentReportOut:
    result = await uc(
        ResolveContentReportInput(
            report_id=report_id,
            resolved_by=str(_admin),
            action=body.action,
            note=body.note,
        )
    )
    if result.is_err():
        raise http_error(result.unwrap_err())
    r = result.unwrap().report
    return ContentReportOut(
        id=r.id,
        book_id=r.book_id,
        reporter_id=r.reporter_id,
        reason=r.reason,
        description=r.description,
        status=r.status,
        resolved_by=r.resolved_by,
        resolution_note=r.resolution_note,
        created_at=r.created_at,
        resolved_at=r.resolved_at,
    )


# ── Admin: self-publishing moderation queue (7.2) ────────────────────────
admin_selfpub_router = APIRouter(
    prefix="/admin/submissions",
    tags=["admin-compliance"],
    dependencies=[Depends(check_admin_rate_limit)],
)


@admin_selfpub_router.get("", response_model=ListSubmissionsOut)
async def list_pending_submissions(
    limit: int = 50,
    offset: int = 0,
    _admin: None = Depends(require_admin_permission("admin.requests", "book.fulfill")),
    uc: ListPendingSubmissionsUseCase = Depends(get_list_pending_submissions_uc),
) -> ListSubmissionsOut:
    result = await uc(ListPendingSubmissionsInput(limit=clamp_limit(limit), offset=clamp_offset(offset)))
    if result.is_err():
        raise http_error(result.unwrap_err())
    return ListSubmissionsOut(
        submissions=[
            SelfPubSubmissionOut(
                id=s.id,
                title=s.title,
                author=s.author,
                description=s.description,
                tags=s.tags,
                file_url=s.file_url,
                license_type=s.license_type,
                status=s.status,
                created_at=s.created_at,
            )
            for s in result.unwrap().submissions
        ]
    )


@admin_selfpub_router.post("/{submission_id}/review", response_model=SelfPubSubmissionOut)
async def review_submission(
    submission_id: str,
    body: ReviewSubmissionIn,
    _admin: None = Depends(require_admin_permission("admin.requests", "book.fulfill")),
    uc: ReviewSubmissionUseCase = Depends(get_review_submission_uc),
) -> SelfPubSubmissionOut:
    result = await uc(
        ReviewSubmissionInput(
            submission_id=submission_id,
            reviewed_by=str(_admin),
            action=body.action,
            note=body.note,
            book_id=body.book_id,
        )
    )
    if result.is_err():
        raise http_error(result.unwrap_err())
    s = result.unwrap().submission
    return SelfPubSubmissionOut(
        id=s.id,
        title=s.title,
        author=s.author,
        status=s.status,
        review_note=s.review_note,
        book_id=s.book_id,
        created_at=s.created_at,
        reviewed_at=s.reviewed_at,
    )
