# STRESS TEST REPORT — Bayan load capacity, limits, optimal sizing

Date: 2026-10-11 (UTC). Method: incremental concurrency ladder (1 → 200 simultaneous users) with
k6 2.2.0 (Docker, repo's own `tests/load` approach) against the live local stack, realistic mixed
read traffic, per-rung latency/throughput/error metrics + host/container resource sampling.
Two ladders: (A) with shipped dev rate limits, (B) with limits lifted to expose true saturation.
No product-code changes; one temporary `.env` override for ladder B, reverted + service restarted
afterwards (verified healthy).

**Bottom line: the system saturates at ~25–50 concurrent users on this box/config (≈85–115 rps
mixed traffic). Optimal: ≤25 concurrent users (p95 < 0.5s, zero errors). First 500s appear at 50
concurrent (Redis pool exhaustion); beyond that latency explodes (p95 2–4.5s at 100–200) while
throughput flatlines at ~100–125 rps. Single uvicorn worker + DB pool of 5 + Redis pool of 20 are
the binding constraints — all tunable (see §7).**

---

## 1. Test setup

| Item | Value |
|---|---|
| Load engine | k6 2.2.0 via Docker (`grafana/k6:2.2.0`, `--network host`), custom `/tmp/stress/ladder.js` (constant-VUs per rung, 40s each, thresholds off — observe, don't abort) |
| Machine | 4 vCPU, 15 GB RAM (11 GB available at start), Docker 29.8 |
| API under test | FastAPI `:8000`, **single uvicorn worker** (`API_WORKERS=1` default), SQLAlchemy pool `pool_size=5`, shared Redis client `max_connections=20` (`infrastructure/bootstrap.py:197`) |
| Traffic mix per iteration | `GET /discover` + `GET /books/search?q=…` + `GET /users/me` + `GET /recommendations` + 0.2s think time (DB + Redis + auth + FTS/trigram on every loop) |
| Identities | 10 pre-registered users (`load-u1…u10`), tokens round-robined across VUs |
| Rungs | 1, 5, 10, 25, 50, 100, 150, 200 concurrent users |
| Resource sampling | 5s snapshots: API/FE process CPU+RSS, PG/Redis container CPU+MEM, load avg (script `/tmp/stress/sample.sh`; note its CSV packs CPU+RSS pairs per field — parsed accordingly) |
| Frontend probe | k6 vs Next.js **dev** server `:3000` (`/discover`, `/auth`, `/design-system`, `/book/1`), 25 + 50 VUs × 30s — §6 (dev-SSR numbers, not production numbers) |

## 2. Ladder A — with shipped dev rate limits (effective per-IP capacity)

Config: IP catch-all `RATE_LIMIT_REQUESTS=1000/min`, tenants on FREE tier (30 req/min each).

| VUs | reqs | rps | p50 (ms) | p95 (ms) | max (ms) | 2xx % | 429s | 5xx | transport errs |
|---|---|---|---|---|---|---|---|---|---|
| 1 | 676 | 16.9 | 8.8 | 16.4 | 29 | 79.3 | 140 | 0 | 0 |
| 5 | 3,040 | 75.7 | 11.0 | 45.0 | 345 | 32.5 | 2,052 | 0 | 0 |
| 10 | 5,576 | 138.7 | 16.3 | 59.9 | 326 | 16.3 | 4,668 | 0 | 0 |
| 25 | 10,148 | 252.3 | 36.4 | 162.1 | 588 | 8.7 | 9,264 | 0 | 0 |
| 50 | 12,812 | 318.6 | 90.7 | 298.9 | 1,182 | 6.1 | 11,849 | 11 | 0 |
| 100 | 12,564 | 308.5 | 237.3 | 539.2 | 1,456 | 6.5 | 11,524 | 0 | 0 |
| 150 | 11,732 | 282.7 | 406.0 | 910.1 | 3,752 | 8.7 | 10,461 | 0 | 0 |
| 200 | 10,664 | 255.8 | 565.6 | 2,095.7 | 6,570 | 13.4 | 8,950 | 0 | 0 |

Reading: from a **single IP**, the shipped limiters cap successful throughput at ~1,000 req/min
(IP budget) + 10×30/min tier budgets — 2xx share collapses from 5 VUs up while **zero saturation
5xx/transport errors** occur (the 11 5xx at 50 VUs are the Redis-pool ceiling from §4 leaking
through, not overload). Latency of *admitted* requests stays usable (p95 < 1s through 150 VUs).
Conclusion A: per-IP effective capacity ≈ **16 successful rps**; abuse-resistant by design, and the
limiters — not hardware — are the ceiling for single-source traffic.

## 3. Ladder B — limits lifted (true saturation point)

Changes for this ladder only: 10 load tenants → ENTERPRISE tier (5,000 req/min each),
`RATE_LIMIT_REQUESTS` 1,000 → 1,000,000, API restarted, fresh logins, Redis buckets flushed.
(Reverted afterwards: `.env` restored from backup, API restarted, `/health/ready` ok + login 200.)

| VUs | reqs | rps | p50 (ms) | p95 (ms) | max (ms) | 2xx % | 429s | 5xx | transport errs |
|---|---|---|---|---|---|---|---|---|---|
| 1 | 644 | 16.0 | 10.1 | 21.5 | 120 | 100.0 | 0 | 0 | 0 |
| 5 | 2,428 | 60.4 | 31.9 | 54.0 | 216 | 100.0 | 0 | 0 | 0 |
| 10 | 3,580 | 89.0 | 48.7 | 168.6 | 406 | 100.0 | 0 | 0 | 0 |
| 25 | 3,528 | 86.2 | 254.0 | 443.0 | 685 | 100.0 | 0 | 0 | 0 |
| 50 | 4,628 | 114.5 | 371.7 | 670.5 | 1,342 | 99.7 | 0 | 15 | 0 |
| 100 | 4,724 | 114.0 | 647.4 | 2,212.6 | 4,534 | 99.6 | 0 | 17 | 0 |
| 150 | 4,332 | 103.0 | 1,062.9 | 4,129.2 | 8,403 | 99.5 | 0 | 22 | 0 |
| 200 | 5,436 | 126.6 | 1,083.8 | 4,463.8 | 12,084 | 99.2 | 0 | 43 | 0 |

Reading:
- **1–10 concurrent: linear and healthy** — 16→89 rps, p95 ≤ 169ms, 100% success.
- **25 concurrent: knee of the curve** — throughput plateaus (86 rps, no gain vs 10 VUs), p50 jumps
  10× (49→254ms), p95 443ms, still 100% success. The system stops scaling here.
- **50 concurrent: limit reached** — first 500s (15, 0.3%), p95 671ms, throughput ceiling ~115 rps.
- **100–200 concurrent: saturated** — throughput flatlines ~100–127 rps, p95 2.2–4.5s, max 12s,
  5xx trickle 0.4–0.8%. No transport-level collapse (TCP/HTTP stack holds; degradation is graceful
  queueing, not a crash).

## 4. Root cause of the first errors (verified in logs + code)

The 5xx at ≥50 VUs are `Exception in ASGI application` caused by
`[TokenStore] Failed to GET blacklist:…: Too many connections`
(`infrastructure/adapters/redis_token_store_adapter.py` via `JwtAdapter` blacklist check on every
authenticated request). The app shares **one Redis client with `max_connections=20`**
(`infrastructure/bootstrap.py:197`), also used by the rate limiter and cache — at ~50+ concurrent
users all 20 connections are checked out and further borrowers fail → 500. Redis *server* is fine
(`maxclients=10000`, only ~21 connected, <4% CPU). Fix: raise `max_connections` (e.g. 100+) and/or
split pools per concern (auth/blacklist vs limiter vs cache). One-line-class change, no redesign.

Secondary constraint: single uvicorn worker + SQLAlchemy `pool_size=5` (`infrastructure/database/
engine.py`, pool warnings reference `API_WORKERS`). At 200 VUs the API process sits at only ~51% of
one core while p95 hits 4.5s — classic pool-exhaustion queueing, not CPU starvation. PG itself never
exceeds ~26% container CPU on this small dataset.

## 5. Resource usage at load (averages per rung)

| Rung | API CPU | API RSS | PG CPU | PG MEM | Redis CPU | Redis MEM | load1 | mem avail |
|---|---|---|---|---|---|---|---|---|
| idle-ish (1 VU) | 7–14% | ~360 MB | 1–2% | ~65–80 MB | ~1% | ~6.5 MB | ~1.2–1.7 | ~11 GB |
| 10 VUs (healthy) | 25% | 382 MB | 15% | 60 MB | 2% | 6.8 MB | 2.1 | 11 GB |
| 25 VUs (knee) | 34% | 391 MB | 26% | 62 MB | 2% | 7.0 MB | 2.8 | 11 GB |
| 100 VUs (saturated) | 44% | 495 MB | 9% | 76 MB | 4% | 7.3 MB | 2.7 | 11 GB |
| 200 VUs (saturated) | 51% | 636 MB | 9% | 79 MB | 3% | 7.3 MB | 2.6 | 10.8 GB |

(% CPU = % of one core for host processes. FE idle ~850MB RSS, ~4–6% CPU — untouched by API load.)
Takeaways: memory headroom is ample (10.8 GB free even at 200 VUs); API RSS grows with queued work
359→636 MB; neither PG nor Redis is the hardware bottleneck — connection/worker *configuration* is.

## 6. Frontend under load (Next.js dev server — NOT production numbers)

| VUs | pages | p50 | p95 | max | success |
|---|---|---|---|---|---|
| 25 | 371 | 1.55s | 2.22s | 3.7s | 100%, 0 failed |
| 50 | 404 | 3.25s | 4.60s | 10.0s | 100%, 0 failed |

`pnpm dev` (Turbopack, unoptimized SSR, no cache) is ~50× slower per page than the API per request.
These numbers characterize the dev server only and must not be used for capacity planning; production
(`next build` + CDN/edge cache + API-backed client navigation) will differ by an order of magnitude.
No 5xx at either level — the FE degrades gracefully too.

## 7. Recommendations — optimal count, peak resources, fixes

**Optimal user count (this hardware + current config): ≤25 concurrent users** (~85 rps mixed traffic,
p95 < 0.5s, zero errors). Conditional band 25–50 (p95 0.5–0.7s, first rare 500s). **Do not plan past
50 concurrent on the current single-worker config** (p95 > 2s, error trickle).

**Resources for peak performance/efficiency (to raise the ceiling, in priority order):**
1. `API_WORKERS=2–4` (or 2×cores) + PG `pool_size` 5 → 20+ with `max_overflow` — attacks the actual
   queueing bottleneck; expected gain 2–4× throughput on this box.
2. Redis client `max_connections` 20 → 100+, separate pools for blacklist/limiter/cache —
   eliminates the 50-VU 500s (the only hard errors observed).
3. Keep tiered rate limits (they proved effective in ladder A); per-IP budget 1,000/min is sane for
   abnormal single-source traffic but should be revisited per deployment behind a load balancer
   (many users share fewer egress IPs — key limiters by user/API key there).
4. Production FE: `next build`, CDN caching for public pages (`/discover`, `/design-system`,
   `/book/*`), and client-side navigation (API JSON, not SSR) for authenticated screens.
5. For >100 sustained concurrent users: horizontal API replicas + LB, managed PG with ≥50
   connections, Redis with eviction + persistence policy reviewed, and re-run this exact ladder
   (scripts kept in `/tmp/stress/`, k6 image cached) to confirm the new ceiling.
6. Optional hardening found en route: translation 503 without provider keys (graceful already);
   consider request timeouts +hedged retries on the JWT blacklist path so a pool squeeze degrades
   to 429/limited instead of 500.

**What was changed and restored:** ladder B only — 10 local test tenants set to ENTERPRISE tier
(local DB rows, harmless), `.env` `RATE_LIMIT_REQUESTS` temporarily 1,000,000 → restored to 1,000
from backup, API restarted twice, `/health/ready` ok + login 200 after restore. Zero product-code
changes. k6 summaries archived at `.evidence-2026-10-10/stress/` (8+8 API rungs, 2 FE rungs,
both result tables).

## 8. Reproduction

```bash
# 1) stack up (prepare-dev-env.sh), 10 load users via POST /auth/register + /auth/login
# 2) tokens -> /tmp/stress/tokens.json (JSON array); k6 image: docker pull grafana/k6:2.2.0
# 3) one rung: docker run --rm --network host -v /tmp/stress:/stress -e BASE_URL=... \
#      -e VUS=<N> -e DUR=40s -e TOKENS_JSON="$(cat tokens.json)" grafana/k6:2.2.0 \
#      run --summary-export=/stress/level-<N>.json /stress/ladder.js
# 4) ladder B precondition: tenants -> ENTERPRISE via POST /billing/select,
#    RATE_LIMIT_REQUESTS=1000000 + API restart (revert both after)
```
