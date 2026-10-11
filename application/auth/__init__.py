"""Auth application layer — IdentityResolver ACL bridge and auth services.

BAYAN AUTH MIGRATION — Phase 11, Batch 11.B
────────────────────────────────────────────
The IdentityResolver is the Anti-Corruption Layer (ACL) that translates
between the legacy world (telegram_id, google_sub) and the new central
UserId world.  Legacy use-cases, repositories, and handlers inject this
port instead of directly querying the old ``users`` table by provider ID.
"""
