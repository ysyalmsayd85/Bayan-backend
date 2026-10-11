"""presentation/api/deps_compliance.py.

Compliance and ingestion use case providers.
Extracted from deps_features.py in Stage 2.3.
"""

from __future__ import annotations

from fastapi import Depends

from application.use_cases.compliance.list_content_reports_uc import ListContentReportsUseCase
from application.use_cases.compliance.list_my_reports_uc import ListMyReportsUseCase
from application.use_cases.compliance.list_my_submissions_uc import ListMySubmissionsUseCase
from application.use_cases.compliance.list_pending_submissions_uc import ListPendingSubmissionsUseCase
from application.use_cases.compliance.report_content_uc import ReportContentUseCase
from application.use_cases.compliance.report_review_uc import ReportReviewUseCase
from application.use_cases.compliance.resolve_content_report_uc import ResolveContentReportUseCase
from application.use_cases.compliance.review_submission_uc import ReviewSubmissionUseCase
from application.use_cases.compliance.submit_book_uc import SubmitBookUseCase
from application.use_cases.create_ingestion_jobs_use_case import CreateIngestionJobsUseCase
from application.use_cases.generate_upload_urls_use_case import GenerateUploadUrlsUseCase
from presentation.api.deps_core import get_container, resolve_dep


def get_report_content_uc(container: object = Depends(get_container)) -> ReportContentUseCase:
    return resolve_dep(container, ReportContentUseCase, "ReportContentUseCase")


def get_report_review_uc(container: object = Depends(get_container)) -> ReportReviewUseCase:
    return resolve_dep(container, ReportReviewUseCase, "ReportReviewUseCase")


def get_list_content_reports_uc(container: object = Depends(get_container)) -> ListContentReportsUseCase:
    return resolve_dep(container, ListContentReportsUseCase, "ListContentReportsUseCase")


def get_resolve_content_report_uc(container: object = Depends(get_container)) -> ResolveContentReportUseCase:
    return resolve_dep(container, ResolveContentReportUseCase, "ResolveContentReportUseCase")


def get_submit_book_uc(container: object = Depends(get_container)) -> SubmitBookUseCase:
    return resolve_dep(container, SubmitBookUseCase, "SubmitBookUseCase")


def get_generate_upload_urls_uc(container: object = Depends(get_container)) -> GenerateUploadUrlsUseCase:
    return resolve_dep(container, GenerateUploadUrlsUseCase, "GenerateUploadUrlsUseCase")


def get_list_pending_submissions_uc(container: object = Depends(get_container)) -> ListPendingSubmissionsUseCase:
    return resolve_dep(container, ListPendingSubmissionsUseCase, "ListPendingSubmissionsUseCase")


def get_review_submission_uc(container: object = Depends(get_container)) -> ReviewSubmissionUseCase:
    return resolve_dep(container, ReviewSubmissionUseCase, "ReviewSubmissionUseCase")


def get_list_my_submissions_uc(container: object = Depends(get_container)) -> ListMySubmissionsUseCase:
    return resolve_dep(container, ListMySubmissionsUseCase, "ListMySubmissionsUseCase")


def get_list_my_reports_uc(container: object = Depends(get_container)) -> ListMyReportsUseCase:
    return resolve_dep(container, ListMyReportsUseCase, "ListMyReportsUseCase")


def get_create_ingestion_jobs_uc(container: object = Depends(get_container)) -> CreateIngestionJobsUseCase:
    return resolve_dep(container, CreateIngestionJobsUseCase, "CreateIngestionJobsUseCase")
