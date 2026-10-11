"""presentation/api/deps_library_content.py.

Library, reader, reviews, and discover use case providers.
Extracted from deps_features.py in Stage 2.3.
"""

from __future__ import annotations

from fastapi import Depends

from application.ports.repositories.reader_repo import ReaderRepo
from application.use_cases.discover.get_discover_feed_uc import GetDiscoverFeedUseCase
from application.use_cases.library.add_book_to_collection_use_case import AddBookToCollectionUseCase
from application.use_cases.library.create_collection_use_case import CreateCollectionUseCase
from application.use_cases.library.delete_collection_use_case import DeleteCollectionUseCase
from application.use_cases.library.get_recently_viewed_use_case import GetRecentlyViewedUseCase
from application.use_cases.library.get_saved_books_use_case import GetSavedBooksUseCase
from application.use_cases.library.list_collections_use_case import ListCollectionsUseCase
from application.use_cases.library.record_recently_viewed_use_case import RecordRecentlyViewedUseCase
from application.use_cases.library.remove_book_from_collection_use_case import RemoveBookFromCollectionUseCase
from application.use_cases.library.save_book_use_case import SaveBookUseCase
from application.use_cases.library.unsave_book_use_case import UnsaveBookUseCase
from application.use_cases.library.update_collection_use_case import UpdateCollectionUseCase
from application.use_cases.reader.add_bookmark_use_case import AddBookmarkUseCase
from application.use_cases.reader.add_note_use_case import AddNoteUseCase
from application.use_cases.reader.delete_bookmark_use_case import DeleteBookmarkUseCase
from application.use_cases.reader.delete_note_anchor_use_case import DeleteNoteAnchorUseCase
from application.use_cases.reader.delete_note_use_case import DeleteNoteUseCase
from application.use_cases.reader.get_book_content_use_case import GetBookContentUseCase
from application.use_cases.reader.get_bookmarks_use_case import GetBookmarksUseCase
from application.use_cases.reader.get_note_anchor_use_case import GetNoteAnchorUseCase
from application.use_cases.reader.get_notes_use_case import GetNotesUseCase
from application.use_cases.reader.update_note_use_case import UpdateNoteUseCase
from application.use_cases.reader.upsert_note_anchor_use_case import UpsertNoteAnchorUseCase
from application.use_cases.reviews.create_review_use_case import CreateReviewUseCase
from application.use_cases.reviews.delete_review_use_case import DeleteReviewUseCase
from application.use_cases.reviews.get_book_reviews_use_case import GetBookReviewsUseCase
from application.use_cases.reviews.get_user_reviews_use_case import GetUserReviewsUseCase
from application.use_cases.reviews.mark_helpful_use_case import MarkHelpfulUseCase
from presentation.api.deps_core import get_container, resolve_dep

# ── Library ───────────────────────────────────────────────────────────────


def get_get_saved_books_uc(container: object = Depends(get_container)) -> GetSavedBooksUseCase:
    return resolve_dep(container, GetSavedBooksUseCase, "GetSavedBooksUseCase")


def get_save_book_uc(container: object = Depends(get_container)) -> SaveBookUseCase:
    return resolve_dep(container, SaveBookUseCase, "SaveBookUseCase")


def get_unsave_book_uc(container: object = Depends(get_container)) -> UnsaveBookUseCase:
    return resolve_dep(container, UnsaveBookUseCase, "UnsaveBookUseCase")


def get_list_collections_uc(container: object = Depends(get_container)) -> ListCollectionsUseCase:
    return resolve_dep(container, ListCollectionsUseCase, "ListCollectionsUseCase")


def get_create_collection_uc(container: object = Depends(get_container)) -> CreateCollectionUseCase:
    return resolve_dep(container, CreateCollectionUseCase, "CreateCollectionUseCase")


def get_update_collection_uc(container: object = Depends(get_container)) -> UpdateCollectionUseCase:
    return resolve_dep(container, UpdateCollectionUseCase, "UpdateCollectionUseCase")


def get_delete_collection_uc(container: object = Depends(get_container)) -> DeleteCollectionUseCase:
    return resolve_dep(container, DeleteCollectionUseCase, "DeleteCollectionUseCase")


def get_add_book_to_collection_uc(container: object = Depends(get_container)) -> AddBookToCollectionUseCase:
    return resolve_dep(container, AddBookToCollectionUseCase, "AddBookToCollectionUseCase")


def get_remove_book_from_collection_uc(container: object = Depends(get_container)) -> RemoveBookFromCollectionUseCase:
    return resolve_dep(container, RemoveBookFromCollectionUseCase, "RemoveBookFromCollectionUseCase")


def get_get_recently_viewed_uc(container: object = Depends(get_container)) -> GetRecentlyViewedUseCase:
    return resolve_dep(container, GetRecentlyViewedUseCase, "GetRecentlyViewedUseCase")


def get_record_recently_viewed_uc(container: object = Depends(get_container)) -> RecordRecentlyViewedUseCase:
    return resolve_dep(container, RecordRecentlyViewedUseCase, "RecordRecentlyViewedUseCase")


# ── Reader ────────────────────────────────────────────────────────────────


def get_reader_repo(container: object = Depends(get_container)) -> ReaderRepo:
    return resolve_dep(container, ReaderRepo, "ReaderRepo")  # type: ignore[type-abstract]


def get_get_bookmarks_uc(container: object = Depends(get_container)) -> GetBookmarksUseCase:
    return resolve_dep(container, GetBookmarksUseCase, "GetBookmarksUseCase")


def get_add_bookmark_uc(container: object = Depends(get_container)) -> AddBookmarkUseCase:
    return resolve_dep(container, AddBookmarkUseCase, "AddBookmarkUseCase")


def get_delete_bookmark_uc(container: object = Depends(get_container)) -> DeleteBookmarkUseCase:
    return resolve_dep(container, DeleteBookmarkUseCase, "DeleteBookmarkUseCase")


def get_get_notes_uc(container: object = Depends(get_container)) -> GetNotesUseCase:
    return resolve_dep(container, GetNotesUseCase, "GetNotesUseCase")


def get_add_note_uc(container: object = Depends(get_container)) -> AddNoteUseCase:
    return resolve_dep(container, AddNoteUseCase, "AddNoteUseCase")


def get_delete_note_uc(container: object = Depends(get_container)) -> DeleteNoteUseCase:
    return resolve_dep(container, DeleteNoteUseCase, "DeleteNoteUseCase")


def get_update_note_uc(container: object = Depends(get_container)) -> UpdateNoteUseCase:
    return resolve_dep(container, UpdateNoteUseCase, "UpdateNoteUseCase")


def get_get_note_anchor_uc(container: object = Depends(get_container)) -> GetNoteAnchorUseCase:
    return resolve_dep(container, GetNoteAnchorUseCase, "GetNoteAnchorUseCase")


def get_upsert_note_anchor_uc(container: object = Depends(get_container)) -> UpsertNoteAnchorUseCase:
    return resolve_dep(container, UpsertNoteAnchorUseCase, "UpsertNoteAnchorUseCase")


def get_delete_note_anchor_uc(container: object = Depends(get_container)) -> DeleteNoteAnchorUseCase:
    return resolve_dep(container, DeleteNoteAnchorUseCase, "DeleteNoteAnchorUseCase")


def get_book_content_uc(container: object = Depends(get_container)) -> GetBookContentUseCase:
    return resolve_dep(container, GetBookContentUseCase, "GetBookContentUseCase")


# ── Reviews ───────────────────────────────────────────────────────────────


def get_create_review_uc(container: object = Depends(get_container)) -> CreateReviewUseCase:
    return resolve_dep(container, CreateReviewUseCase, "CreateReviewUseCase")


def get_book_reviews_uc(container: object = Depends(get_container)) -> GetBookReviewsUseCase:
    return resolve_dep(container, GetBookReviewsUseCase, "GetBookReviewsUseCase")


def get_user_reviews_uc(container: object = Depends(get_container)) -> GetUserReviewsUseCase:
    return resolve_dep(container, GetUserReviewsUseCase, "GetUserReviewsUseCase")


def get_mark_helpful_uc(container: object = Depends(get_container)) -> MarkHelpfulUseCase:
    return resolve_dep(container, MarkHelpfulUseCase, "MarkHelpfulUseCase")


def get_delete_review_uc(container: object = Depends(get_container)) -> DeleteReviewUseCase:
    return resolve_dep(container, DeleteReviewUseCase, "DeleteReviewUseCase")


# ── Discover ──────────────────────────────────────────────────────────────


def get_discover_feed_uc(container: object = Depends(get_container)) -> GetDiscoverFeedUseCase:
    return resolve_dep(container, GetDiscoverFeedUseCase, "GetDiscoverFeedUseCase")
