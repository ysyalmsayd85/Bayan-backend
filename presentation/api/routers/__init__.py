"""presentation/api/routers/__init__.py.

──────────────────────────────────────────────────────────────────────────────
Router package aggregation.

Exposes a single ``api_router`` that mounts every resource router, plus the
individual routers for selective inclusion.

Wiring (one-line change in entrypoints/api_main.py)
───────────────────────────────────────────────────
Replace the Step-4 single include:

    from presentation.api.routers.books_router import router as books_router
    app.include_router(books_router)

with the aggregate include:

    from presentation.api.routers import api_router
    app.include_router(api_router)

This mounts books + requests + admin in one call.
"""

from __future__ import annotations

from fastapi import APIRouter

from presentation.api.routers.admin_books_router import router as admin_books_router
from presentation.api.routers.admin_router import router as admin_router
from presentation.api.routers.admin_system_router import router as admin_system_router
from presentation.api.routers.api_key_router import router as api_key_router
from presentation.api.routers.auth_router import router as auth_router
from presentation.api.routers.authors_router import router as authors_router
from presentation.api.routers.billing_router import router as billing_router
from presentation.api.routers.books_router import router as books_router
from presentation.api.routers.categories_router import router as categories_router
from presentation.api.routers.chat_router import router as chat_router
from presentation.api.routers.compliance_router import admin_report_router as admin_report_router
from presentation.api.routers.compliance_router import admin_selfpub_router as admin_selfpub_router
from presentation.api.routers.compliance_router import my_reports_router as my_reports_router
from presentation.api.routers.compliance_router import report_router as compliance_report_router
from presentation.api.routers.compliance_router import review_report_router as review_report_router
from presentation.api.routers.compliance_router import selfpub_router as compliance_selfpub_router
from presentation.api.routers.discover_router import router as discover_router
from presentation.api.routers.gamification_router import router as gamification_router
from presentation.api.routers.library_router import router as library_router
from presentation.api.routers.notification_router import notifications_pref_router
from presentation.api.routers.notification_router import router as notification_router
from presentation.api.routers.offline_router import router as offline_router
from presentation.api.routers.push_router import router as push_router
from presentation.api.routers.rbac_router import router as rbac_router
from presentation.api.routers.reader_router import reader_progress_router as reader_progress_router
from presentation.api.routers.reader_router import router as reader_router
from presentation.api.routers.recommendations_router import router as recommendations_router
from presentation.api.routers.requests_router import router as requests_router
from presentation.api.routers.reviews_router import router as reviews_router
from presentation.api.routers.session_router import router as session_router
from presentation.api.routers.translation_router import router as translation_router
from presentation.api.routers.users_router import router as users_router
from presentation.api.routers.vocabulary_router import router as vocabulary_router
from presentation.api.routers.websocket_router import router as websocket_router

__all__ = [
    "admin_books_router",
    "admin_report_router",
    "admin_router",
    "admin_selfpub_router",
    "admin_system_router",
    "api_key_router",
    "api_router",
    "auth_router",
    "authors_router",
    "billing_router",
    "books_router",
    "categories_router",
    "chat_router",
    "compliance_report_router",
    "compliance_selfpub_router",
    "discover_router",
    "gamification_router",
    "library_router",
    "my_reports_router",
    "notification_router",
    "notifications_pref_router",
    "offline_router",
    "push_router",
    "rbac_router",
    "reader_progress_router",
    "reader_router",
    "recommendations_router",
    "requests_router",
    "review_report_router",
    "reviews_router",
    "session_router",
    "translation_router",
    "users_router",
    "vocabulary_router",
    "websocket_router",
]

api_router = APIRouter()
api_router.include_router(auth_router)
api_router.include_router(books_router)
api_router.include_router(authors_router)
api_router.include_router(categories_router)
api_router.include_router(requests_router)
api_router.include_router(session_router)
api_router.include_router(users_router)
api_router.include_router(library_router)
api_router.include_router(admin_books_router)
api_router.include_router(admin_router)
api_router.include_router(admin_system_router)
api_router.include_router(rbac_router)
api_router.include_router(api_key_router)
api_router.include_router(reader_router)
api_router.include_router(reader_progress_router)
api_router.include_router(recommendations_router)
api_router.include_router(reviews_router)
api_router.include_router(discover_router)
api_router.include_router(notification_router)
api_router.include_router(notifications_pref_router)
api_router.include_router(offline_router)
api_router.include_router(push_router)
api_router.include_router(chat_router)
api_router.include_router(gamification_router)
api_router.include_router(compliance_report_router)
api_router.include_router(compliance_selfpub_router)
api_router.include_router(admin_report_router)
api_router.include_router(admin_selfpub_router)
api_router.include_router(review_report_router)
api_router.include_router(my_reports_router)
api_router.include_router(billing_router)
api_router.include_router(translation_router)
api_router.include_router(vocabulary_router)
api_router.include_router(websocket_router)
