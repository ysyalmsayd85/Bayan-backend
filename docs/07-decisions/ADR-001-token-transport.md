# ADR-001 — Bearer tokens in body, memory-only access + httpOnly refresh (R16)

> Status: ACCEPTED · Verified `800f0f2`, 2026-10-10.

**Context.** SPA needs tokens in JS-reachable form at mint time; XSS/storage theft is the
threat (`docs/security.md` §5, deep-integration §7).

**Decision.** Mint handlers return raw tokens in JSON (`TokenOut`); access lives in memory
only (`_inMemoryAccessToken`), refresh in httpOnly `SameSite=Strict` `bayan_refresh`
(`Path=/`, `Secure`⇐`COOKIE_SECURE`); nothing token-shaped is logged; IDB holds access+`exp`
only (R13); no tokens in URLs (R11/R12). Rotation with reuse-kill (D3, R4-05 client lock).

**Consequences.** No silent resurrections (epoch guard), no cookie/CSRF surface (no
readable session cookie), but auth JSON needs `Cache-Control: no-store` (open) and IDB
residual is accepted risk. Revisit on native-client or asymmetric-JWT moves.
