# ADR-005 — WebSocket first-frame auth (R11)

> Status: ACCEPTED · Verified `800f0f2`, 2026-10-10.

**Context.** WS handshake URLs leak into proxy/access logs; pre-fix code took `?token=`,
skipped Origin checks, and re-authed every 60 s (`websocket_router.py:115-160`,
`presentation/api/websocket.py` manager).

**Decision.** `WS /api/v1/ws/{user_id}`: `?token=` rejected (1008), Origin checked
pre-auth, per-IP handshake budget, `accept()` then mandatory first-frame
`{"type":"auth","token"}` ≤30 s or close (1008). Revoked tokens die at next connect;
in-socket revalidation policy is future work.

**Consequences.** Handshake carries zero credentials; FE `websocket.ts` speaks the
first-frame protocol. Any new realtime surface copies this file's order
(URL-reject → origin → budget → accept → auth-frame), not the old query-param pattern.
