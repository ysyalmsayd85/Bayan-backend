# Archive index — read-only history (Phase 1, 2026-10-10)

Nothing here is maintained. Each file is a point-in-time record moved with `git mv`
(history preserved). For current truth see `docs/_evidence/` (Phase 0 baseline at
`c2b2996`, tag `docs-baseline-2026-10-10`) and `SYSTEM_DOCUMENTATION_AUDIT_AND_RECREATION_PLAN.md`.

Code-truth pointers below use Phase 0 verified counts: FE 19 `page.tsx` / 33 API modules /
16 stores / 39 hooks / 10 locales / 25 `NEXT_PUBLIC_*` / 269 unit-test files / 38 e2e specs;
BE 36 router files / ~202 endpoint surface / 53 tables / 56 migrations / 188 test files.

## contracts/ — superseded contract versions (Phase 2, 2026-10-10)
| File | Note |
|---|---|
| API_CONTRACT-v2.8.md | Ex-FE `docs/handoff/API_CONTRACT.md`. `zamzam-bot` era, Railway URLs, ~110 catalogued ops, D1–D18 (D17/D18 PLANNED). Superseded by `docs/04-contracts/API_CONTRACT.md` v3.0 (≈203 surface). Its per-endpoint bodies were never re-verified live. |

## audits/ — point-in-time audits, assessments, test logs
| File | Date / scope | Superseded by / note |
|---|---|---|
| BAYAN_FULL_SYSTEM_AUDIT_REPORT.md | 2026-09-12 full-system, HEAD 3f08ad5 | Baseline only; R1–R4 fixed since (`reader_router.py:317`) |
| BAYAN_DEEP_INTEGRATION_SECURITY_AUDIT_REPORT.md | 2026-09-13 auth-transport deep-dive | R6–R10 fixed; MEDIUMs feed `docs/06-security.md` backlog |
| FRONTEND_DEEP_AUDIT_REPORT.md | 2026-09-20 FE surface, D1–D12 | Newest audit; findings become backlog, not docs |
| QA_E2E_AUDIT_REPORT.md | 2026-09-19 live E2E, 0 open P0 | Last green E2E proof; replace on next full run |
| AUDIT_REPORT.md (FE root) | 2026-07-14 | Superseded by Aug 26–29 audits (claims false today) |
| BAYAN_FRONTEND_AUDIT_REPORT.md (FE root) | 2026-08-29, 137-endpoint contract | Latest comprehensive baseline; pending contracts → backlog |
| BAYAN_FRONTEND_DEEP_SYSTEM_AUDIT.md (FE root) | 2026-08-26 + valuation | Refined by 08-29 report; valuation stale |
| FRONTEND_SELF_DISCOVERY_REPORT.md (FE root) | 2026-08-26 file inventory | File map only; counts stale |
| FRONTEND_ANALYSIS.md (FE root) | Build/i18n/CSP analysis | "No CSP" false — `middleware.ts` has nonce CSP |
| system-simulation-report.md (FE tests) | 2026-07-09, 510 tests | Superseded (269 test files today) |
| SAAS_EVALUATION_REPORT.md | Jul 2026 ("Tests: None") | False today (billing UI, CI/e2e exist) |
| frontend-SYSTEM_ASSESSMENT.md | 2026-07-15 FE full-stack | Counts stale |
| frontend-review-coverage-report.md | 2026-08-26, 19% touched | Stale after Sep–Oct phases |
| READINESS_ASSESSMENT.md | 2026-07-15, 7.8/10 | Counts stale |
| performance-report.md | 2026-08-26 Lighthouse | Evidence superseded by perf-phases; budgets kept |
| PHASE3_REPORT.md (handoff) | 2026-07-04, 135/135 | Superseded by contract v2.8 137/137 |
| security-audit.md | 2026-08-26 Phase 9 | CSP table feeds `docs/06-security.md` |
| profile-settings-audit.md | 2026-08-26, 29 files | Minor issues → backlog |
| integration-testing.md | 2026-08-26 Phase 10 | Process feeds `e2e-qa.md`; results stale |
| backend-SYSTEM_ASSESSMENT.md | 2026-07-15 BE full-stack (503 files/36 migr.) | Counts stale (56 migr. today) |
| PHASE_0_5_COMPLETION_REPORT.md (BE root) | 2026-09-02 P0–P5 status | Open P4/P5 items → overview backlog |
| COMPONENT_STATUS_REPORT.md (BE root) | 2026-07-12, 160 endpoints | Superseded (~202 today) |
| PROGRESS_REPORT.md (BE root) | 2026-07-12, BUG-1..9 | Superseded by Phase 0–5 report |
| SIMULATION_REPORT.md (BE root) | 2026-07-12 sim ledger | Superseded; predates green CI |
| INTERNAL_CONNECTIONS_REPORT.md (BE root) | DI wiring audit | Fixes assumed done by Aug arch set |
| SYSTEM_SCAN_REPORT.md (scan_results) | 2026-06-30 bring-up log | `zamzam_*` era; historical only |

## incidents/ — outage / failure diagnoses (historical record; verify fix before closing)
| File | Incident |
|---|---|
| RAILWAY_DIAGNOSIS.md (FE docs) | 2026-07-05 register hang (blocking smtplib); v2.8 notes non-blocking fix |
| Bayan-Diagnostic-Report-EN.md (BE root) | 2026-07-19 Google sign-in `No response` (unbaked `NEXT_PUBLIC_API_BASE_URL` + CSP) |

## perf-phases/ — MASTER_PLAN execution logs, Sep 20–Oct 01 (newest evidence; logs, not docs)
00-baseline, 01-shell, 02-auth-account, 03-discovery, 04-reader, 05-content-surfaces,
06-bayan-chat, 07-billing-admin. Gates/budgets feed new ops docs; qualifier on 04
(prod E2E not re-run) still applies.

## architecture/ — backend static-audit set, 2026-08-03 (Graphify 9265 nodes)
`00-index.md` (ex-COMPREHENSIVE_SYSTEM_REPORT, synthesis, E1–E36) + 13 detail reports.
REFACTORING_PLAN.md lives under `plans/active/` (still actionable, R1–R24 unexecuted).

## plans/ — proposals and superseded plans (do not execute as-is; re-verify vs code)
| File | Note |
|---|---|
| TRANSLATION_VOCABULARY_DESIGN_SPEC.md | Premise "no vocab/SRS" false (vocab store + router exist) |
| UI_UX_IMPLEMENTATION_PLAN.md | Partially done; backlog only |
| design-proposal.md + implementation-plan.md | Pair; check `globals.css` before reuse |
| ENHANCEMENT_PLAN.md | Premise "zero tests" false (269 files); re-estimate if revived |

## plans/active/ — still actionable (status headers added only when closed/moved again)
| File | Status at archive time |
|---|---|
| BAYAN_FIX_PLAN.md | R1–R30 Phases 1–6; Phase 1 COMPLETE (R1 verified `reader_router.py:317`) |
| BAYAN_FRONTEND_BACKEND_LINKING_PLAN.md | Linking open; flag-flip rule feeds `04-contracts` |
| FRONTEND_100_PERCENT_MASTER_PLAN.md | Gates G1–G10 feed `e2e-qa.md`; execution logged in perf-phases |
| TENANCY_PHASE_2_PLAN.md (ex-BE docs) | Unstarted F2 hardening; defers to `docs/security.md` Phase-1 |
| REFACTORING_PLAN.md (ex-arch) | R1–R24 largely unexecuted |

## Deleted in Phase 1 (consumed task prompts, not docs; summaries in plan §A1–A3)
`bi.md`, `bix.md`, `HHH.md` — removed with `git rm`. Outputs they ordered
(`QA_E2E_AUDIT_REPORT.md`, `BAYAN_FULL_SYSTEM_AUDIT_REPORT.md`) are archived above.
