# Frontend — Design system

> **Verified against:** `800f0f2`, 2026-10-10. Expands living `DESIGN_SYSTEM.md`
> (all file refs re-checked); proposal verdict from `app/globals.css` tokens.

## 1. Stack & primitives

Next.js 16 + React 19 + Tailwind v4 + shadcn/Base-UI (`components/ui/`, verified:
`button.tsx` + input/sheet/toggle/dropdown/empty-state/skeleton per DESIGN_SYSTEM table).
Shared: offline-banner, adaptive-image (`next/image` + connection awareness),
page-transition (RTL-aware), scroll-to-top, install-banner, bottom-nav.
Hooks: `use-language, use-reduced-data, use-reading-sync, use-theme-color, use-api-error`
(error code → Arabic). Patterns reference: `tests/stores/auth-store.test.ts`,
`tests/hooks/use-auth.test.ts`.

## 2. Tokens (current, `app/globals.css`)

- Primary indigo-270: `--primary oklch(0.45 0.24 270)` light / `(0.65 0.19 270)` dark;
  heading font `--font-reem-kufi` (`:8,211`).
- Secondary amber-80 + `--gold` + `--flame` tokens present (`:33-45,77-78`).
- Glass set: `--glass*, --glass-shadow` (indigo-tinted), status `--success/--warning/--info`
  with `-bg` dark variants; category colors `lib/data/category-colors.ts` (48, oklch bg +
  hex fg — verified present); P3 `@media (dynamic-range: high)` enhancement.
- A11y (all in code): icon-button `aria-label`, `aria-live` regions/toasts, listbox
  keyboard nav, focus-trapped dialogs + Escape, `#main-content` skip link
  (`app/layout.tsx:255,276`), `prefers-reduced-motion/data` respected, `hc:` utilities.

## 3. Proposal verdict (`archive/plans/design-proposal.md` + `implementation-plan.md`)

**Direction implemented — do not re-execute.** Proposal asked indigo `#4338CA` +
amber `#D97706` + glass + Reem Kufi + bento; code has indigo-270 primary, amber-80
secondary/gold/flame, full glass set, Reem Kufi headings. Remaining deltas (if any:
bento grids, motion pass) are new work, not the proposal — file separately.

## 4. Stale in old docs

FE `README` "primary blue `#1D4ED8`" (tokens are oklch indigo now — change `--primary`,
not a hex); "15 files, 4–5h" refresh estimates (predate the token system).
