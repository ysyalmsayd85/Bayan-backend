# Backup & Restore Runbook

Operational guide for backing up and restoring the Bayan PostgreSQL database,
and for validating that backups are restorable (point-in-time + schema
round-trip). Backups are produced automatically by the worker's scheduled job;
this runbook covers the manual and incident-recovery flows.

---

## 1. How backups are produced

The worker runs a scheduled backup loop (`_run_backup_loop` in
`entrypoints/worker_main.py`) when `BACKUP_ENABLED` is true. Each cycle:

1. Runs `pg_dump -F c` (custom format) into `BACKUP_DIR`.
2. Validates the new dump with `pg_restore --list` (`BackupAdapter.verify_backup`).
   An invalid (truncated/corrupt) archive is **pruned immediately**.
3. Cleans up dumps older than `BACKUP_RETENTION_DAYS` and keeps at most
   `BACKUP_MAX_COUNT`.

Relevant settings (see `.env.example` / `config/settings.py`):

| Setting                | Default | Meaning                          |
|------------------------|---------|----------------------------------|
| `BACKUP_ENABLED`       | true    | Enable the scheduled loop        |
| `BACKUP_DIR`           | `./backups` | Where dumps are stored       |
| `BACKUP_INTERVAL_HOURS`| 6       | Hours between backups            |
| `BACKUP_RETENTION_DAYS`| 30      | Age-based retention              |
| `BACKUP_MAX_COUNT`     | 10      | Max dumps kept                   |

## 2. Taking a manual backup

```bash
# Dry/reason-check the DSN used locally (must be a plain postgres:// URL)
docker compose exec worker python - <<'PY'
import asyncio, os
from infrastructure.adapters.backup_adapter import BackupAdapter

async def run():
    a = BackupAdapter(BACKUP_DIR := "backups", database_url=os.environ["DATABASE_URL"])
    path = await a.create_backup()
    ok = await a.verify_backup(path)
    print("backup:", path, "verified:", ok)

asyncio.run(run())
PY
```

Or directly:

```bash
pg_dump -h $DB_HOST -p $DB_PORT -U $DB_USER -F c -f backups/manual_$(date +%Y%m%d_%H%M%S).dump $DB_NAME
```

## 3. Integrity validation (schema round-trip)

A backup is only as good as its ability to be restored. Before trusting a dump:

```bash
# 1. Structure-only check — reads the archive header, no DB needed.
pg_restore --list backups/NAME.dump >/dev/null && echo "archive OK"

# 2. In CI / staging: full round-trip on a disposable database.
#    Creates the schema, then confirms the dump lists the expected objects.
pg_restore --list backups/NAME.dump | grep -q 'TABLE data privat' && echo "contains data"
```

A pre-prod **restore smoke test** is the strongest guarantee, and doubles as a
schema round-trip (migrate → dump → restore → compare):

```bash
createdb bayan_restore_test
# Each restore is validated by the adapter: a non-zero pg_restore exit code
# makes BackupAdapter.restore_backup return False (fail-loud) instead of a
# misleading success.
pg_restore -h $DB_HOST -p $DB_PORT -U $DB_USER --clean --if-exists \
  -d bayan_restore_test backups/NAME.dump
# Sanity: verify object counts match production expectations
psql -h $DB_HOST -U $DB_USER -d bayan_restore_test \
  -c "SELECT count(*) FROM information_schema.tables WHERE table_schema NOT IN ('pg_catalog','information_schema');"
dropdb bayan_restore_test
```

## 4. Restore (incident recovery)

Restoring **replaces** the target database contents; `--clean` drops existing
objects first.

```bash
pg_restore -h $DB_HOST -p $DB_PORT -U $DB_USER \
  --clean --if-exists --no-owner --no-privileges \
  -d $DB_NAME backups/NAME.dump
```

Guidelines:

- Point `DATABASE_URL` at the recovery DB, not the live one.
- Confirm with the owning team before restoring over a live database.
- After restore, sanity-check: users, books, and a fresh read query.
- The adapter (`BackupAdapter.restore_backup`) returns `False` when
  `pg_restore` exits non-zero — treat any `False` as an incident, not a warning.

## 5. Automated verification in CI

`run_migrations.py` (see `scripts/`) migrations are exercised in `.github/workflows/ci.yml`
on a clean Postgres service. To add an end-to-end backup/restore check, extend that
job to: `pg_dump` the migrated schema → restore into a second database → assert both
schemas match (`information_schema` table/column sets).

---

## Definitions of done (P4-9)

- [x] `docker-compose up` on a clean data-dir produces a schema + green migrations.
- [ ] `pg_dump` restore verified against a live DB (manual smoke test, step 3).
- [x] Secret redaction test in the export tool (`export_code.py` redacts `.env`/PEM).
- [x] Runbook updated (this document).
