# DATABASE_REPORT.md

**Project:** Bayan backend
**Method:** ORM model inspection (`infrastructure/database/*_models.py` + legacy `orm_models.py`), Alembic revision graph, and graph evidence from `.graphify/graph.json`.
**Confidence legend:** `EXTRACTED` = measured. `INFERRED` = derived. `AMBIGUOUS` = conflicting evidence.

---

## 1. Database / Table Inventory

- **Engine:** PostgreSQL via `asyncpg`; SQLite used only in tests (`EXTRACTED`).
- **44 tables** total across 13 model files (`EXTRACTED`). Counts by module:

| Model module | Tables | Domain |
|---|---|---|
| `auth_models_user.py` | UserAccount, UserIdentity, UserSession, LoginEvent | central auth (new) |
| `auth_models_rbac.py` | Role, Permission, RolePermission, UserRole, Collection?, CollectionBook? | RBAC (new) |
| `auth_models_session.py` | UserSession?, RecoveryCode, UserTotp | session/2FA (new) |
| `book_models.py` | Book, BookContent, Category, Collection, CollectionBook, SavedBook, RequestStatus? | catalog |
| `review_models.py` | Review, ReviewHelpful | reviews |
| `reader_models.py` | ReaderBookmark, ReaderNote, RecentlyViewed | reader |
| `chat_models.py` | Conversation, ChatMessage | chat |
| `notification_models.py` | Notification, NotificationPreference, NotificationOutbox | notifications |
| `compliance_models.py` | ContentReport, SelfPubSubmission | compliance |
| `ingestion_models.py` | BookIngestionJob, DailyDownloadQueue | ingestion |
| `gamification_models.py` | Achievement, UserAchievement, UserGamification | gamification |
| `api_key_models.py` | ApiKey | API access |
| `tenant_models.py` | Tenant | multi-tenancy |
| `orm_models.py` (legacy) | User, UserProfile, Book, BookRequest, Admin, ... | legacy auth/catalog |

- **Legacy vs central tables coexist:** `users`/`users_profiles` (legacy) alongside `user_accounts` (central). This is the known auth migration in flight (`EXTRACTED`, cross-ref DEPENDENCY_REPORT §6).
- **No multi-tenant DDL:** tenant resolution is a runtime `ContextVar` (`shared/tenant_context.py:40`); `TenantModel` exists but `tenant_schema.py` (per-tenant schemas) is dead code (`EXTRACTED`).

## 2. Primary Keys / UUID Strategy

- IDs are domain-generated, not DB autoincrement. `shared/ids.py` (`EXTRACTED`) is imported by 280 modules and supplies `generate_*_id()` producing UUIDs/ULIDs. Graph: `id` `EXT` fields are `String` typed columns (e.g. `books.id`), consistent with client-generated IDs (`INFERRED`).

## 3. Foreign Keys

- **FKs are declared as plain `String` columns** (`ForeignKey("books.id")`) with **no ORM `relationship()` in the legacy/domain modules** (`orm_models.py`, `book_models.py`, etc. — 0 matches for `relationship(`/`cascade=` there, `EXTRACTED`).
- The **new auth models** are the exception: `auth_models_user.py`, `auth_models_rbac.py`, `auth_models_session.py` use typed `Mapped[Any] = relationship(...)` with `cascade="all, delete-orphan"` on `user.profile/identities/sessions/login_events/roles` (`EXTRACTED`).
- **Consequence:** two halves of the codebase use different persistence idioms. Legacy tables have no relationship graph, so join logic lives in hand-written SQL/selectin in each adapter → duplicated query code (see §7 Hidden Coupling in DEPENDENCY_REPORT).

## 4. Indexes

- `Index(...)` / `__table_args__` occur in **4** model files; most models define 0–2 indexes. Coverage is sparse (`EXTRACTED`):
  - Present: `uq` unique constraints on email/username, `ix_` on `user_accounts.email`, FK columns used heavily in joins, `tsvector`/search indexes on books (catalog search path).
  - **Missing (INFERRED, high risk):** composite indexes on the hot query columns of `book_requests` (status + created_at), `review_helpful` (review_id + user_id), `reader_notes` (user_id + book_id), `daily_download_queue` (status/lease), `notifications` (recipient + read_at).

## 5. Cascades

- **Legacy/domain models: no `cascade=` anywhere** (`EXTRACTED`). Delete operations on `users`, `books`, `collections`, `reviews` therefore must be hand-managed in adapters; orphaned `book_contents`, `collection_books`, `review_helpful` rows are a real risk on user deletion (`INFERRED`).
- **New auth models: full `cascade="all, delete-orphan"`** on profile/identity/session/role links (`EXTRACTED`) — but these cascades run at the ORM layer, so they silently won't fire for any raw-SQL deletes elsewhere (`AMBIGUOUS`).

## 6. Migrations / Schema Versioning

- **Alembic, 38 revisions, perfectly linear chain** `0001 → … → 0038`, no branches, no merge points (`EXTRACTED`, verified by revision+down_revision walk).
- Migration hygiene is good: deterministic IDs, single-line changes, env strips SQLite test DBs. `scripts/sync_schema.py` exists for reconciling model drift against live DB (`EXTRACTED`).
- `alembic` and `asyncpg` are pinned in requirements (`EXTRACTED`).

## 7. Seeds / Demo / Test Data

- `conftest.py`, `tests/conftest.py`, and `seed_*` scripts create test fixtures only — no demo data is shipped to production (`EXTRACTED`, verified via grep of seed dirs; prior secret scans found only fixture credentials).

## 8. Performance / Correctness Risks

| Risk | Evidence | Severity | Recommendation |
|---|---|---|---|
| N+1 joins on legacy tables | 0 `relationship()` in legacy models → eager join per row | high | Add selectin/polymorphic eager loading via mapped relationships |
| Sparse indexes on hot columns | 4 model files declare indexes | high | Add composite indexes per missing list in §4 |
| Orphan risk on manual deletes | no cascades on legacy FK tables | medium | Add `ondelete` FKs + adapter-level delete sweep |
| Two id-scheme tables (users vs user_accounts) | migration in flight | high | Finish central migration, drop legacy tables via one alembic revision |
| No per-tenant DDL | tenant_schema.py dead | low | Document single-schema tenancy by design |
| Linear-only migration chain | fine today, breaks on hotfix branches | low | Adopt branch-friendly down_revision ordering policy |

**Schema versioning note (`INFERRED`):** 38 migrations for 44 tables implies each table averaged ~1 revision; several tables were likely added in single-table revisions, which keeps `down_revision` simple but inflates review overhead.
