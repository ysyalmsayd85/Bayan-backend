# ADR-004 — Non-blocking SMTP (Jul 2026 outage fix)

> Status: ACCEPTED · Verified `800f0f2`, 2026-10-10.

**Context.** `POST /auth/register` hung: blocking `smtplib` ran on the event loop
(`archive/incidents/RAILWAY_DIAGNOSIS.md`).

**Decision.** `email_adapter.py` keeps stdlib `smtplib` (10 s timeout) but offloads the
blocking call via `asyncio.to_thread` (`:77`); verification codes still ride Redis
(`verify:{email}:{code}`, 10 min TTL) so mail latency never blocks registration.

**Consequences.** Outage class closed; mail slowness degrades to code-expiry UX, not
hangs. Follow-up territory (not decided): mail queue/retries, provider failover.
