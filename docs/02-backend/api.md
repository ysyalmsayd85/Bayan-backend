# Backend — API map (router → prefix)

> **Verified against:** `800f0f2`, 2026-10-10. Generated from decorator parse + include-chain
> resolution (`docs/_evidence/endpoints.inventory.json`). Normative op list:
> `docs/04-contracts/endpoints.catalog.md` (every op has file:line). All served under
> `/api/v1` (`presentation/api/app.py:195`) except noted.

| Router file | Mount | Ops | Auth |
|---|---|---|---|
| `auth_router.py` | `/auth` | 15 | public+mixed |
| `books_router.py` | `/books` | 5 | mixed (optional/user) |
| `reader_router.py` | `/books` + `/users/me/reading-progress` (2 routers) | 16 | user JWT |
| `authors_router.py` | `/authors` | 2 | public |
| `categories_router.py` | `/categories` | 1 | public |
| `discover_router.py` | `/discover` | 1 | public (optional-user) |
| `recommendations_router.py` | `/recommendations` | 1 | public (optional-user) |
| `chat_router.py` | `/chat` | 15 | user JWT |
| `translation_router.py` | `/translate` | 1 | user JWT |
| `vocabulary_router.py` | `/vocabulary` | 9 | user JWT |
| `library_router.py` | `/users/me` | 11 | user JWT |
| `gamification_router.py` | `/users/me/gamification` | 3 | user JWT |
| `notification_router.py` | `/users/me/notifications` (+prefs) | 6 | user JWT |
| `push_router.py` | `/users/me/notifications/push` | 2 | user JWT |
| `offline_router.py` | `/offline` | 4 | user JWT |
| `users_router.py` | `/users` | 17 | user JWT |
| `requests_router.py` | `/requests` | 4 | user JWT |
| `reviews_router.py` | — (absolute paths) | 5 | user JWT |
| `session_router.py` | `/sessions` | 3 | session-required |
| `api_key_router.py` | `/api-keys` | 3 | user JWT |
| `billing_router.py` | `/billing` | 6 | user JWT (+tenant) |
| `rbac_router.py` | `/roles` | 4 | admin |
| `admin_router.py` | `/admin` | 10 | admin |
| `admin_books_router.py` | `/admin/books` | 8 | admin |
| `admin_system_router.py` | `/admin/system` (+3 nested sub-routers) | 28 | admin |
| `compliance_router.py` | `/books,/reviews,/library,/reports,/admin/content-reports,/admin/submissions` (6 routers) | 10 | mixed |
| `local_storage_router.py` | `/internal/storage` — **local backend only** (`STORAGE_BACKEND=local`, `app.py:199-204`) | 1 | internal |
| `websocket_router.py` | `WS /ws/{user_id}` (R11 first-frame auth) | 1 | R11 |
| `health.py` | `/`, `/health*`, `/metrics` at root (`add_api_route`) | 5 | public |

`admin` = router-level `Depends(require_admin_any)` (JWT-with-admin-role or `X-Admin-Key`,
fail-closed 503 when unset). Totals: 197 decorator ops + WS + 5 system ≈ 203.
Deltas vs snapshots: `docs/04-contracts/API_CONTRACT.md` §4.
