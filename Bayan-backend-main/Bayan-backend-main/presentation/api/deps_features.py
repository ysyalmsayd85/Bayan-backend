"""presentation/api/deps_features.py.

Thin re-export aggregator for all feature use case providers.
Split from a single 521-line file in Stage 2.3.

Sub-modules:
  - deps_billing_profile  — billing and profile providers
  - deps_library_content  — library, reader, reviews, discover providers
  - deps_social           — notifications, chat, gamification providers
  - deps_compliance       — compliance and ingestion providers
"""

from __future__ import annotations

# Re-export everything so existing imports from deps_features still work.
from presentation.api.deps_billing_profile import (  # noqa: F401
    get_billing_history_uc,
    get_billing_port,
    get_current_plan_uc,
    get_get_profile_use_case,
    get_list_tiers_uc,
    get_login_history_use_case,
    get_preferences_use_case,
    get_quota_port,
    get_select_tier_uc,
    get_update_preferences_use_case,
    get_update_profile_use_case,
    get_upload_avatar_use_case,
    get_user_activity_use_case,
    get_user_stats_use_case,
)
from presentation.api.deps_compliance import (  # noqa: F401
    get_create_ingestion_jobs_uc,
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
)
from presentation.api.deps_library_content import (  # noqa: F401
    get_add_book_to_collection_uc,
    get_add_bookmark_uc,
    get_add_note_uc,
    get_book_content_uc,
    get_book_reviews_uc,
    get_create_collection_uc,
    get_create_review_uc,
    get_delete_bookmark_uc,
    get_delete_collection_uc,
    get_delete_note_anchor_uc,
    get_delete_note_uc,
    get_delete_review_uc,
    get_discover_feed_uc,
    get_get_bookmarks_uc,
    get_get_note_anchor_uc,
    get_get_notes_uc,
    get_get_recently_viewed_uc,
    get_get_saved_books_uc,
    get_list_collections_uc,
    get_mark_helpful_uc,
    get_reader_repo,
    get_record_recently_viewed_uc,
    get_remove_book_from_collection_uc,
    get_save_book_uc,
    get_unsave_book_uc,
    get_update_collection_uc,
    get_update_note_uc,
    get_upsert_note_anchor_uc,
    get_user_reviews_uc,
)
from presentation.api.deps_social import (  # noqa: F401
    get_archive_conversation_uc,
    get_chat_repo,
    get_create_conversation_uc,
    get_daily_checkin_uc,
    get_delete_chat_history_uc,
    get_delete_chat_message_uc,
    get_delete_conversation_uc,
    get_delete_notification_uc,
    get_edit_chat_message_uc,
    get_gamification_state_uc,
    get_get_chat_history_uc,
    get_list_checkins_uc,
    get_list_conversations_uc,
    get_list_notifications_uc,
    get_mark_all_notifications_read_uc,
    get_mark_notification_read_uc,
    get_notification_prefs_uc,
    get_react_to_message_uc,
    get_regenerate_chat_message_uc,
    get_remove_reaction_uc,
    get_rename_conversation_uc,
    get_send_chat_message_stream_uc,
    get_send_chat_message_uc,
    get_toggle_pin_conversation_uc,
    get_update_notification_prefs_uc,
    get_upload_chat_image_uc,
)
from presentation.api.deps_vocabulary import (  # noqa: F401
    get_create_word_uc,
    get_delete_word_uc,
    get_get_due_words_uc,
    get_get_stats_uc,
    get_get_word_uc,
    get_import_words_uc,
    get_list_words_uc,
    get_submit_review_uc,
    get_update_word_uc,
    get_vocab_repo,
)
