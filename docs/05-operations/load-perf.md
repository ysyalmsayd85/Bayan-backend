# Operations — Load & performance

> **Verified against:** `800f0f2`, 2026-10-10. Budgets carried from the Aug 2026
> perf report (archived); enforcement status re-checked in `next.config.mjs`.

## 1. Budgets (Aug 2026 — NOT enforced in config at HEAD)

LCP < 2.5 s · CLS < 0.1 · TBT < 200 ms. `next.config.mjs` contains **no**
`experimental.webVitals` block (verified) — budgets are recorded intent, not gates.
Re-establish (config or LHCI) before citing them as enforced. Confirmed present:
AVIF/WebP (`images.formats`), bundle-analyzer (`ANALYZE=true`), code-split admin tabs,
sized `<Image>`s, SW caching (report §2, carried).

## 2. k6 load suite (living, kept: `tests/load/README.md`)

Scenarios `auth/book_detail/search/mixed_load.js` + `run_k6.sh` + `compare_baseline.py`
vs `baseline.json` (p95 +20 % / errors +5 pp / min-requests gates) + `seed_load_test_data.py`
(`loadtest@example.com`, 40 books). Needs: running stack + `k6` (or `grafana/k6:2.2.0`
fallback). **Rate-limit trap:** stock dev stack 429s at 60 req/min — raise
`RATE_LIMIT_REQUESTS`/`AUTH_RATE_LIMIT_ATTEMPTS` for runs only (CI job does);
never in production. CI: `.github/workflows/load-tests.yml`. Baselines are
environment-specific — re-record after hardware/migration changes.

## 3. Backend perf notes (from Aug arch set, carried as backlog)

No app-level cache, N+1s, OFFSET pagination, unbounded harvest fan-out (P1–P9);
pool 5/5 per worker. None re-profiled here — treat as suspects, not findings.
