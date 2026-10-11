<!-- GENERATED from endpoints.inventory.json — do not hand-edit; regen via Phase-2 script -->

### `admin_backup_routes.py` — auth: admin

| Method | Path | Source |
|---|---|---|
| `GET` | `/api/v1/admin/system/backup/status` | `admin_backup_routes.py:67` |
| `POST` | `/api/v1/admin/system/backup/create` | `admin_backup_routes.py:121` |
| `POST` | `/api/v1/admin/system/backup/restore/{backup_name}` | `admin_backup_routes.py:202` |
| `POST` | `/api/v1/admin/system/backup/toggle-auto` | `admin_backup_routes.py:275` |
| `GET` | `/api/v1/admin/system/backup/download/{backup_name}` | `admin_backup_routes.py:314` |

### `admin_books_router.py` — auth: admin

| Method | Path | Source |
|---|---|---|
| `POST` | `/api/v1/admin/books/upload-urls` | `admin_books_router.py:97` |
| `POST` | `/api/v1/admin/books/ingest` | `admin_books_router.py:152` |
| `GET` | `/api/v1/admin/books/ingest-jobs` | `admin_books_router.py:202` |
| `PUT` | `/api/v1/admin/books/ingest-jobs/{job_id}` | `admin_books_router.py:230` |
| `POST` | `/api/v1/admin/books/ingest-jobs/{job_id}/retry` | `admin_books_router.py:257` |
| `DELETE` | `/api/v1/admin/books/ingest-jobs/{job_id}` | `admin_books_router.py:272` |
| `PUT` | `/api/v1/admin/books/{book_id}` | `admin_books_router.py:303` |
| `DELETE` | `/api/v1/admin/books/{book_id}` | `admin_books_router.py:350` |

### `admin_monitoring_reports.py` — auth: admin

| Method | Path | Source |
|---|---|---|
| `GET` | `/api/v1/admin/system/monitoring/rules` | `admin_monitoring_reports.py:56` |
| `POST` | `/api/v1/admin/system/monitoring/rules` | `admin_monitoring_reports.py:85` |
| `DELETE` | `/api/v1/admin/system/monitoring/rules/{rule_id}` | `admin_monitoring_reports.py:153` |
| `GET` | `/api/v1/admin/system/monitoring/alerts` | `admin_monitoring_reports.py:183` |
| `GET` | `/api/v1/admin/system/reports/types` | `admin_monitoring_reports.py:210` |
| `POST` | `/api/v1/admin/system/reports/generate` | `admin_monitoring_reports.py:234` |

### `admin_router.py` — auth: admin

| Method | Path | Source |
|---|---|---|
| `GET` | `/api/v1/admin/stats` | `admin_router.py:121` |
| `GET` | `/api/v1/admin/audit-log` | `admin_router.py:135` |
| `GET` | `/api/v1/admin/users` | `admin_router.py:153` |
| `POST` | `/api/v1/admin/users/{user_id}/toggle-status` | `admin_router.py:192` |
| `POST` | `/api/v1/admin/users/{user_id}/toggle-admin` | `admin_router.py:220` |
| `GET` | `/api/v1/admin/admin-users` | `admin_router.py:269` |
| `POST` | `/api/v1/admin/admin-users/grant` | `admin_router.py:294` |
| `POST` | `/api/v1/admin/admin-users/revoke` | `admin_router.py:311` |
| `GET` | `/api/v1/admin/requests` | `admin_router.py:331` |
| `PUT` | `/api/v1/admin/requests/{request_id}` | `admin_router.py:355` |

### `admin_system_health.py` — auth: admin

| Method | Path | Source |
|---|---|---|
| `GET` | `/api/v1/admin/system/health` | `admin_system_health.py:58` |
| `GET` | `/api/v1/admin/system/metrics` | `admin_system_health.py:106` |
| `GET` | `/api/v1/admin/system/config` | `admin_system_health.py:197` |
| `GET` | `/api/v1/admin/system/cache` | `admin_system_health.py:218` |
| `POST` | `/api/v1/admin/system/cache/flush` | `admin_system_health.py:239` |
| `POST` | `/api/v1/admin/system/cache/flush-pattern` | `admin_system_health.py:255` |

### `admin_system_ops.py` — auth: admin

| Method | Path | Source |
|---|---|---|
| `GET` | `/api/v1/admin/system/jobs` | `admin_system_ops.py:44` |
| `GET` | `/api/v1/admin/system/audit-stats` | `admin_system_ops.py:71` |
| `GET` | `/api/v1/admin/system/ingestion-stats` | `admin_system_ops.py:125` |
| `POST` | `/api/v1/admin/system/maintenance/purge-failed-jobs` | `admin_system_ops.py:155` |
| `POST` | `/api/v1/admin/system/maintenance/cleanup-sessions` | `admin_system_ops.py:173` |
| `POST` | `/api/v1/admin/system/maintenance/vacuum-db` | `admin_system_ops.py:193` |
| `POST` | `/api/v1/admin/system/maintenance/rebuild-search-index` | `admin_system_ops.py:207` |
| `GET` | `/api/v1/admin/system/storage` | `admin_system_ops.py:224` |
| `GET` | `/api/v1/admin/system/services` | `admin_system_ops.py:243` |
| `POST` | `/api/v1/admin/system/services/{service_name}/toggle` | `admin_system_ops.py:265` |
| `GET` | `/api/v1/admin/system/stats-overview` | `admin_system_ops.py:308` |

### `admin_user_mgmt_routes.py` — auth: admin

| Method | Path | Source |
|---|---|---|
| `GET` | `/api/v1/admin/system/users/presence` | `admin_user_mgmt_routes.py:75` |
| `GET` | `/api/v1/admin/system/queue` | `admin_user_mgmt_routes.py:152` |
| `GET` | `/api/v1/admin/system/admin-room/permissions` | `admin_user_mgmt_routes.py:207` |
| `POST` | `/api/v1/admin/system/admin-room/assign` | `admin_user_mgmt_routes.py:268` |
| `POST` | `/api/v1/admin/system/admin-room/revoke` | `admin_user_mgmt_routes.py:317` |
| `GET` | `/api/v1/admin/system/admin-room/audit` | `admin_user_mgmt_routes.py:364` |

### `api_key_router.py` — auth: user(JWT)

| Method | Path | Source |
|---|---|---|
| `GET` | `/api/v1/api-keys` | `api_key_router.py:48` |
| `POST` | `/api/v1/api-keys` | `api_key_router.py:73` |
| `DELETE` | `/api/v1/api-keys/{key_id}` | `api_key_router.py:105` |

### `auth_router.py` — auth: public+mixed

| Method | Path | Source |
|---|---|---|
| `POST` | `/api/v1/auth/telegram` | `auth_router.py:172` |
| `POST` | `/api/v1/auth/google` | `auth_router.py:202` |
| `POST` | `/api/v1/auth/refresh` | `auth_router.py:234` |
| `POST` | `/api/v1/auth/logout` | `auth_router.py:287` |
| `POST` | `/api/v1/auth/login` | `auth_router.py:341` |
| `POST` | `/api/v1/auth/register` | `auth_router.py:388` |
| `POST` | `/api/v1/auth/verify-email` | `auth_router.py:416` |
| `POST` | `/api/v1/auth/resend-verification` | `auth_router.py:436` |
| `POST` | `/api/v1/auth/link-email` | `auth_router.py:455` |
| `POST` | `/api/v1/auth/export-data` | `auth_router.py:489` |
| `POST` | `/api/v1/auth/forgot-password` | `auth_router.py:552` |
| `POST` | `/api/v1/auth/reset-password` | `auth_router.py:567` |
| `POST` | `/api/v1/auth/2fa` | `auth_router.py:590` |
| `POST` | `/api/v1/auth/otp/send` | `auth_router.py:635` |
| `POST` | `/api/v1/auth/otp/verify` | `auth_router.py:679` |

### `authors_router.py` — auth: public

| Method | Path | Source |
|---|---|---|
| `GET` | `/api/v1/authors` | `authors_router.py:37` |
| `GET` | `/api/v1/authors/{author_id}` | `authors_router.py:67` |

### `billing_router.py` — auth: user(JWT)

| Method | Path | Source |
|---|---|---|
| `GET` | `/api/v1/billing/tiers` | `billing_router.py:108` |
| `POST` | `/api/v1/billing/select` | `billing_router.py:129` |
| `GET` | `/api/v1/billing/current` | `billing_router.py:143` |
| `POST` | `/api/v1/billing/checkout` | `billing_router.py:166` |
| `GET` | `/api/v1/billing/history` | `billing_router.py:185` |
| `POST` | `/api/v1/billing/webhook` | `billing_router.py:224` |

### `books_router.py` — auth: mixed

| Method | Path | Source |
|---|---|---|
| `GET` | `/api/v1/books/search` | `books_router.py:106` |
| `GET` | `/api/v1/books/{book_id}` | `books_router.py:202` |
| `GET` | `/api/v1/books/{book_id}/license` | `books_router.py:240` |
| `GET` | `/api/v1/books/{book_id}/download` | `books_router.py:272` |
| `GET` | `/api/v1/books/{book_id}/download-file` | `books_router.py:322` |

### `categories_router.py` — auth: public

| Method | Path | Source |
|---|---|---|
| `GET` | `/api/v1/categories` | `categories_router.py:20` |

### `chat_router.py` — auth: user(JWT)

| Method | Path | Source |
|---|---|---|
| `POST` | `/api/v1/chat/send` | `chat_router.py:120` |
| `POST` | `/api/v1/chat/images/upload` | `chat_router.py:163` |
| `GET` | `/api/v1/chat/history` | `chat_router.py:193` |
| `DELETE` | `/api/v1/chat/history` | `chat_router.py:241` |
| `GET` | `/api/v1/chat/conversations` | `chat_router.py:262` |
| `POST` | `/api/v1/chat/conversations` | `chat_router.py:292` |
| `PATCH` | `/api/v1/chat/conversations/{conversation_id}/rename` | `chat_router.py:318` |
| `POST` | `/api/v1/chat/conversations/{conversation_id}/pin` | `chat_router.py:342` |
| `POST` | `/api/v1/chat/conversations/{conversation_id}/archive` | `chat_router.py:364` |
| `DELETE` | `/api/v1/chat/conversations/{conversation_id}` | `chat_router.py:386` |
| `POST` | `/api/v1/chat/messages/{message_id}/react` | `chat_router.py:406` |
| `DELETE` | `/api/v1/chat/messages/{message_id}/react` | `chat_router.py:431` |
| `DELETE` | `/api/v1/chat/messages/{message_id}` | `chat_router.py:456` |
| `PATCH` | `/api/v1/chat/messages/{message_id}` | `chat_router.py:474` |
| `POST` | `/api/v1/chat/regenerate` | `chat_router.py:501` |

### `compliance_router.py` — auth: mixed (user JWT for report/submit/my-* paths, admin for `/admin/*` paths)

| Method | Path | Source |
|---|---|---|
| `POST` | `/api/v1/books/{book_id}/report` | `compliance_router.py:92` |
| `POST` | `/api/v1/reviews/{review_id}/report` | `compliance_router.py:127` |
| `POST` | `/api/v1/library/upload-url` | `compliance_router.py:162` |
| `GET` | `/api/v1/reports` | `compliance_router.py:215` |
| `POST` | `/api/v1/library/submit` | `compliance_router.py:252` |
| `GET` | `/api/v1/library/submissions` | `compliance_router.py:291` |
| `GET` | `/api/v1/admin/content-reports` | `compliance_router.py:332` |
| `POST` | `/api/v1/admin/content-reports/{report_id}/resolve` | `compliance_router.py:361` |
| `GET` | `/api/v1/admin/submissions` | `compliance_router.py:401` |
| `POST` | `/api/v1/admin/submissions/{submission_id}/review` | `compliance_router.py:429` |

### `discover_router.py` — auth: public(optional-user)

| Method | Path | Source |
|---|---|---|
| `GET` | `/api/v1/discover` | `discover_router.py:32` |

### `gamification_router.py` — auth: user(JWT)

| Method | Path | Source |
|---|---|---|
| `GET` | `/api/v1/users/me/gamification` | `gamification_router.py:45` |
| `POST` | `/api/v1/users/me/gamification/checkin` | `gamification_router.py:76` |
| `GET` | `/api/v1/users/me/gamification/checkins` | `gamification_router.py:103` |

### `library_router.py` — auth: user(JWT)

| Method | Path | Source |
|---|---|---|
| `GET` | `/api/v1/users/me/saved-books` | `library_router.py:148` |
| `POST` | `/api/v1/users/me/saved-books/{book_id}` | `library_router.py:182` |
| `DELETE` | `/api/v1/users/me/saved-books/{book_id}` | `library_router.py:194` |
| `GET` | `/api/v1/users/me/collections` | `library_router.py:209` |
| `POST` | `/api/v1/users/me/collections` | `library_router.py:237` |
| `PUT` | `/api/v1/users/me/collections/{collection_id}` | `library_router.py:265` |
| `DELETE` | `/api/v1/users/me/collections/{collection_id}` | `library_router.py:285` |
| `POST` | `/api/v1/users/me/collections/{collection_id}/books` | `library_router.py:296` |
| `DELETE` | `/api/v1/users/me/collections/{collection_id}/books/{book_id}` | `library_router.py:309` |
| `GET` | `/api/v1/users/me/recently-viewed` | `library_router.py:324` |
| `POST` | `/api/v1/users/me/recently-viewed` | `library_router.py:352` |

### `local_storage_router.py` — auth: internal(local-only)

| Method | Path | Source |
|---|---|---|
| `PUT` | `/api/v1/internal/storage/upload/{object_key:path}` | `local_storage_router.py:56` |

### `notification_router.py` — auth: user(JWT)

| Method | Path | Source |
|---|---|---|
| `GET` | `/api/v1/users/me/notifications` | `notification_router.py:56` |
| `POST` | `/api/v1/users/me/notifications/{notification_id}/read` | `notification_router.py:91` |
| `POST` | `/api/v1/users/me/notifications/read-all` | `notification_router.py:108` |
| `DELETE` | `/api/v1/users/me/notifications/{notification_id}` | `notification_router.py:119` |
| `GET` | `/api/v1/users/me/notification-preferences` | `notification_router.py:139` |
| `PUT` | `/api/v1/users/me/notification-preferences` | `notification_router.py:152` |

### `offline_router.py` — auth: user(JWT)

| Method | Path | Source |
|---|---|---|
| `GET` | `/api/v1/offline/downloads` | `offline_router.py:83` |
| `POST` | `/api/v1/offline/downloads/{book_id}` | `offline_router.py:112` |
| `DELETE` | `/api/v1/offline/downloads/{book_id}` | `offline_router.py:159` |
| `POST` | `/api/v1/offline/downloads/{book_id}/open` | `offline_router.py:172` |

### `push_router.py` — auth: user(JWT)

| Method | Path | Source |
|---|---|---|
| `POST` | `/api/v1/users/me/notifications/push/subscribe` | `push_router.py:58` |
| `DELETE` | `/api/v1/users/me/notifications/push/subscribe` | `push_router.py:84` |

### `rbac_router.py` — auth: admin

| Method | Path | Source |
|---|---|---|
| `GET` | `/api/v1/roles` | `rbac_router.py:47` |
| `POST` | `/api/v1/roles/assign` | `rbac_router.py:74` |
| `POST` | `/api/v1/roles/revoke` | `rbac_router.py:93` |
| `GET` | `/api/v1/roles/permissions` | `rbac_router.py:112` |

### `reader_router.py` — auth: user(JWT)

| Method | Path | Source |
|---|---|---|
| `GET` | `/api/v1/books/{book_id}/bookmarks` | `reader_router.py:137` |
| `POST` | `/api/v1/books/{book_id}/bookmarks` | `reader_router.py:153` |
| `DELETE` | `/api/v1/books/{book_id}/bookmarks/{bookmark_id}` | `reader_router.py:166` |
| `GET` | `/api/v1/books/{book_id}/notes` | `reader_router.py:179` |
| `POST` | `/api/v1/books/{book_id}/notes` | `reader_router.py:206` |
| `DELETE` | `/api/v1/books/{book_id}/notes/{note_id}` | `reader_router.py:229` |
| `PATCH` | `/api/v1/books/{book_id}/notes/{note_id}` | `reader_router.py:242` |
| `GET` | `/api/v1/books/{book_id}/notes/{note_id}/anchor` | `reader_router.py:266` |
| `PUT` | `/api/v1/books/{book_id}/notes/{note_id}/anchor` | `reader_router.py:282` |
| `DELETE` | `/api/v1/books/{book_id}/notes/{note_id}/anchor` | `reader_router.py:304` |
| `GET` | `/api/v1/books/{book_id}/content` | `reader_router.py:317` |
| `GET` | `/api/v1/books/{book_id}/reading-progress` | `reader_router.py:357` |
| `PUT` | `/api/v1/books/{book_id}/reading-progress` | `reader_router.py:372` |
| `GET` | `/api/v1/users/me/reading-progress/{book_id}` | `reader_router.py:400` |
| `PUT` | `/api/v1/users/me/reading-progress/{book_id}` | `reader_router.py:415` |
| `GET` | `/api/v1/users/me/reading-progress` | `reader_router.py:436` |

### `recommendations_router.py` — auth: public(optional-user)

| Method | Path | Source |
|---|---|---|
| `GET` | `/api/v1/recommendations` | `recommendations_router.py:33` |

### `requests_router.py` — auth: user(JWT)

| Method | Path | Source |
|---|---|---|
| `POST` | `/api/v1/requests` | `requests_router.py:74` |
| `GET` | `/api/v1/requests` | `requests_router.py:101` |
| `GET` | `/api/v1/requests/{request_id}` | `requests_router.py:123` |
| `DELETE` | `/api/v1/requests/{request_id}` | `requests_router.py:144` |

### `reviews_router.py` — auth: user(JWT)

| Method | Path | Source |
|---|---|---|
| `GET` | `/api/v1/books/{book_id}/reviews` | `reviews_router.py:60` |
| `GET` | `/api/v1/reviews` | `reviews_router.py:84` |
| `POST` | `/api/v1/reviews` | `reviews_router.py:104` |
| `POST` | `/api/v1/reviews/{review_id}/helpful` | `reviews_router.py:123` |
| `DELETE` | `/api/v1/reviews/{review_id}` | `reviews_router.py:135` |

### `session_router.py` — auth: user(JWT)

| Method | Path | Source |
|---|---|---|
| `GET` | `/api/v1/sessions` | `session_router.py:54` |
| `DELETE` | `/api/v1/sessions/{session_id}` | `session_router.py:81` |
| `DELETE` | `/api/v1/sessions` | `session_router.py:106` |

### `translation_router.py` — auth: user(JWT)

| Method | Path | Source |
|---|---|---|
| `POST` | `/api/v1/translate` | `translation_router.py:27` |

### `users_router.py` — auth: user(JWT)

| Method | Path | Source |
|---|---|---|
| `GET` | `/api/v1/users/me` | `users_router.py:298` |
| `GET` | `/api/v1/users/me/profile` | `users_router.py:320` |
| `PUT` | `/api/v1/users/me/profile` | `users_router.py:346` |
| `GET` | `/api/v1/users/me/stats` | `users_router.py:370` |
| `GET` | `/api/v1/users/me/activity` | `users_router.py:382` |
| `DELETE` | `/api/v1/users/me` | `users_router.py:407` |
| `PUT` | `/api/v1/users/me/password` | `users_router.py:424` |
| `POST` | `/api/v1/users/me/email/change` | `users_router.py:446` |
| `POST` | `/api/v1/users/me/email/confirm` | `users_router.py:464` |
| `GET` | `/api/v1/users/me/2fa/status` | `users_router.py:486` |
| `POST` | `/api/v1/users/me/2fa/setup` | `users_router.py:514` |
| `POST` | `/api/v1/users/me/2fa/verify` | `users_router.py:530` |
| `POST` | `/api/v1/users/me/2fa/disable` | `users_router.py:548` |
| `POST` | `/api/v1/users/me/avatar` | `users_router.py:570` |
| `GET` | `/api/v1/users/me/login-history` | `users_router.py:607` |
| `GET` | `/api/v1/users/me/preferences` | `users_router.py:635` |
| `PUT` | `/api/v1/users/me/preferences` | `users_router.py:647` |

### `vocabulary_router.py` — auth: user(JWT)

| Method | Path | Source |
|---|---|---|
| `GET` | `/api/v1/vocabulary/stats` | `vocabulary_router.py:101` |
| `GET` | `/api/v1/vocabulary/review/due` | `vocabulary_router.py:112` |
| `POST` | `/api/v1/vocabulary/review` | `vocabulary_router.py:124` |
| `POST` | `/api/v1/vocabulary/import` | `vocabulary_router.py:149` |
| `GET` | `/api/v1/vocabulary` | `vocabulary_router.py:176` |
| `POST` | `/api/v1/vocabulary` | `vocabulary_router.py:210` |
| `GET` | `/api/v1/vocabulary/{word_id}` | `vocabulary_router.py:240` |
| `PATCH` | `/api/v1/vocabulary/{word_id}` | `vocabulary_router.py:252` |
| `DELETE` | `/api/v1/vocabulary/{word_id}` | `vocabulary_router.py:284` |
