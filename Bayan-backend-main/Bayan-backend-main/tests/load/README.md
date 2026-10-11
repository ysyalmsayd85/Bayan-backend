# Load & performance-regression tests (E3)

k6-based load scenarios for the Bayan API plus a CI regression gate.

| File | Scenario |
|------|----------|
| `auth_load.js` | login happy-path + invalid-login attempts |
| `book_detail_load.js` | book detail / license and authenticated download, bookmarks, notes, content |
| `search_load.js` | text, category, filtered, and empty search |
| `mixed_load.js` | weighted mix of all the above |
| `run_k6.sh` | orchestrator — runs scenarios, exports JSON summaries |
| `compare_baseline.py` | regression gate vs `baseline.json` |
| `seed_load_test_data.py` | idempotent books + login user for the corpus |
| `baseline.json` | recorded latency/error-rate reference |

## Prerequisites

- A running stack: Postgres + Redis, migrated, seeded, with the API up.
- `k6` on `PATH` (grabbed from `https://k6.io/docs/getting-started/installation/`)
  or Docker (the runner falls back to the `grafana/k6:2.2.0` image).

## Seed the corpus

```bash
DATABASE_URL=postgresql+asyncpg://postgres:postgres@localhost:5432/bayan_test \
  uv run python tests/load/seed_load_test_data.py
```

Creates `loadtest@example.com` / `LoadTest123!` and 40 books (titles/authors/tags
matching the k6 keyword corpus, with `file_url` + `license_type` set so the
license/download scenarios succeed).

## Run the suite

```bash
BASE_URL=http://localhost:8000 \
TEST_USER_EMAIL=loadtest@example.com \
TEST_USER_PASSWORD=LoadTest123! \
BOOK_IDS=1,2,3,4,5,6,7,8,9,10 \
tests/load/run_k6.sh
```

Per-scenario JSON summaries land in `tests/load/results/*.json`. The runner
returns non-zero when any k6 threshold (latency/error-rate SLOs) is breached;
set `ALLOW_THRESHOLD_FAILURE=1` to capture metrics without failing.

> **Rate limits.** The API rate-limits per IP (default 60 req/min). Load tests
> will 429 against a stock dev stack. For load runs raise
> `RATE_LIMIT_REQUESTS` and `AUTH_RATE_LIMIT_ATTEMPTS` (the load-test CI job
> sets these). Never run production with those raised.

## Record / refresh the baseline

```bash
uv run python tests/load/compare_baseline.py --record
```

Writes the current `tests/load/results/*.json` metrics into `baseline.json`.
Baselines are environment-specific — re-record after a hardware/stack change
(e.g. new runner type, DB migration affecting query shape).

## CI regression gate

```bash
uv run python tests/load/compare_baseline.py
```

Fails (exit 1) when any scenario:

- made fewer than `--min-requests` (default 20) requests,
- regressed p95 latency by more than `--max-latency-regression-pct`
  (default 20%) vs baseline,
- worsened its error rate by more than `--error-rate-budget` (default +5
  percentage points).

Wired into CI by `.github/workflows/load-tests.yml`.