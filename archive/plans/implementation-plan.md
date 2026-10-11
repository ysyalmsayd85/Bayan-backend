# Bayan Design Refresh — Implementation Plan

> 5 stages, ~4-5 hours total. Each stage is self-contained and independently testable.

---

## Stage 1 — Foundation: Color & Typography

**Goal:** Establish the new design tokens without changing any component logic.

### Files to change

| File | Change |
|---|---|
| `app/globals.css` | Update `:root` and `.dark` color tokens. Replace Tajawal in `@theme` with just `--font-heading: Reem Kufi 700-900` + `--font-mono: Geist Mono`. Add amber/gold accent tokens to core palette. Update glass shadow to indigo-tinted. |
| `app/layout.tsx` | Remove `Tajawal` font import + variable. Keep `Cairo`, `Reem_Kufi`, `Geist_Mono`. |
| `lib/motion.ts` | Add `pageTransition` variant (fade + Y slide, 300ms spring) and `cardHover` transition (scale 1.02, colored shadow). |

### Color token changes

```
:root {
  --primary: oklch(0.45 0.24 270);       /* #4338CA — Deep Indigo (was blue) */
  --secondary: oklch(0.65 0.16 80);       /* #D97706 — Amber (was emerald) */
  --accent: same as secondary              /* unified accent */
  --background: oklch(0.99 0.01 85);      /* warm off-white (was cool) */
  --gold: same as secondary, now core     /* was orphan token */
}
.dark {
  --bg-deep: #0a0a0c;
  --bg-base: #050506;
  --bg-elevated: #121214;
  /* glass shadow: indigo tint */
  --glass-shadow: 0 8px 32px -8px rgba(67,56,202,0.15);
}
```

### Typography weight changes

```
Theme heading: Reem Kufi 700-900 (was 400-700)
Theme body: Cairo 400-500 (unchanged)
Theme mono: Geist Mono (already loaded, now wired to --font-mono)
```

### Deliverable check
- [ ] `npm run test` passes (snapshots may need `--update` if any test asserts color values)
- [ ] Visual check: app loads with new colors, no missing fonts

---

## Stage 2 — Bento Grid Layouts

**Goal:** Restructure explore, discover, and library screens from uniform grids to asymmetric bento grids.

### Files to change

| File | Change |
|---|---|
| `components/explore/explore-screen.tsx` | Restructure hero + grid into bento layout. Hero card spans 2 cols on md+, smaller cards fill remaining cells. |
| `components/explore/category-grid.tsx` | Adjust grid template to allow varied card spans per category. |
| `components/discover/discover-screen.tsx` | Mix content rows with bento sections. Hero row → 2-col span, recommendation row → 3-col grid with varied heights. |
| `components/discover/content-row.tsx` | Accept optional `layout` prop (`row` \| `bento`), render grid differently. |
| `components/library/library-grid.tsx` | Collection cards in bento arrangement. Featured collection spans 2 cols. |
| `components/library/collection-card.tsx` | Support optional `span` prop for grid column/row span. |

### Bento grid pattern

```tsx
// Template pattern (Tailwind)
<div className="grid grid-cols-2 md:grid-cols-4 gap-4 auto-rows-[200px]">
  <div className="col-span-2 row-span-2"> {/* Hero card */} </div>
  <div className="col-span-1 row-span-1"> {/* Small card */} </div>
  <div className="col-span-1 row-span-1"> {/* Small card */} </div>
  <div className="col-span-2 row-span-1"> {/* Wide card */} </div>
</div>
```

### Deliverable check
- [ ] Grids render correctly at 375px (single column stack), 768px (2 cols), 1024px+ (full bento)
- [ ] No layout shift or overflow
- [ ] `npm run test` passes

---

## Stage 3 — Interaction & Micro-animations

**Goal:** Add hover states, press states, page transitions, and animated indicators.

### Files to change

| File | Change |
|---|---|
| `components/explore/book-card.tsx` | Scale hover 1.02, indigo-tinted shadow on hover, glass overlay on cover image, subtle top-edge highlight. Wrap in `motion.div` with `whileHover`. |
| `components/bottom-nav.tsx` | Replace static active indicator with `layoutId` spring animation. Add `backdrop-filter` blur. Scale press 0.97. Hairline top border instead of solid. |
| `app/layout.tsx` | Wrap `{children}` in `AnimatePresence mode="wait"` with page key. |
| `app/page.tsx` + all page files | Add `motion.div` wrapper using `pageTransition` variant from `lib/motion.ts`. Each page gets a unique `key` (route path). |
| `components/skeletons.tsx` | Change shimmer base color to indigo-tinted (`--primary/10`), animate with `animate-pulse`. |
| `lib/motion.ts` | Add `pageTransition` and `cardHover` as described in Stage 1. |

### Interaction spec

```tsx
// Page transition
const pageTransition: Variants = {
  initial: { opacity: 0, y: 8 },
  animate: { opacity: 1, y: 0, transition: { type: 'spring', stiffness: 260, damping: 25 } },
  exit: { opacity: 0, y: -4, transition: { duration: 0.15 } },
}

// Card hover
<motion.div whileHover={{ scale: 1.02, boxShadow: '0 8px 32px -8px rgba(67,56,202,0.15)' }}
  transition={{ type: 'spring', stiffness: 300, damping: 24 }}>
```

### Deliverable check
- [ ] Page transitions smooth on route change (no flash)
- [ ] Card hover feels natural, not janky
- [ ] Bottom nav indicator animates between active tabs
- [ ] `prefers-reduced-motion` respected (add `@media (prefers-reduced-motion)` or framer-motion's `useReducedMotion`)

---

## Stage 4 — Chat Interface Redesign

**Goal:** Modern, clean, improved chat UI. This is a standalone stage — touches only `components/bayan/`.

### Current state audit

| Component | Issues |
|---|---|
| `bayan-ai-screen.tsx` (476 lines) | Monolithic. Mixes layout, search bar, selection mode, loading state, empty state, error state, message list in one file. Hard to maintain. |
| `chat-message.tsx` (315 lines) | Long message collapse, context menu, copy, selection checkboxes, search highlighting, streaming indicator — all in one component. |
| `chat-input.tsx` | Functional but visually basic. Voice button + send button are separate concerns in a single form. |
| `suggested-prompts.tsx` | Works but visually flat — horizontal scroll with glass pills, no visual hierarchy. |
| `empty-state.tsx` | Dual-mode (with/without prompts). Grid layout for prompts feels cramped on mobile. |
| `markdown-renderer.tsx` | Solid technically but uses `react-syntax-highlighter` (heavy). Prose styling is handled by `prose-bayan` CSS — worth evolving. |
| `button.tsx`, `input.tsx`, `card.tsx`, `skeleton.tsx` | Duplicate primitives that shadow `components/ui/`. These should be consolidated or visually synced. |
| `voice-input-button.tsx` | Clean animation but uses `bg-destructive` for recording state (red = error, confusing). |

### Changes

#### 4a — Extract `MessageList` from `bayan-ai-screen.tsx`

Create `components/bayan/message-list.tsx`:
- Receives `messages[]`, `searchQuery`, `selectionMode`, etc. as props
- Renders `ChatMessage` list with `AnimatePresence` + `staggerContainer`
- Scroll-to-bottom button (FAB) with unread count badge
- Empty state when no messages
- Loading skeleton when `isLoadingHistory`
- Error state inline

**Purpose:** Reduce `bayan-ai-screen.tsx` from 476 lines to ~200. Clear separation: screen orchestrates, list renders messages.

#### 4b — Refresh `chat-message.tsx`

| Element | Change |
|---|---|
| Bubble design | Switch to rounded-xl (16px) with glass-surface bg for assistant, solid primary tint for user. Remove hard-coded 80% max-width, use `max-w-[75%] md:max-w-[65%]`. |
| Avatar | Assistant: subtle indigo-tinted circle with `Sparkles` icon. User: muted circle with user initial or generic icon. |
| Timestamp | Smaller (`text-[0.65rem]`), muted, positioned inside bubble bottom-right. |
| Copy button | Always visible on hover (group-hover pattern), not hidden in a context menu. |
| Long message collapse | Keep but use animated height transition (`AnimatePresence` + `motion.div` with `overflow: hidden`) instead of current manual `scrollHeight` check at 320px. |
| Streaming indicator | Animated pulse dots (three dots bouncing) instead of static "..." text. |
| Selection mode | Keep checkboxes but make them overlay on the bubble edge (position absolute, top-left for RTL) rather than pushing content. |
| Search highlight | Keep existing `chat-search-highlight` class — works well. Add smooth scroll animation when navigating matches. |

**Bubble variants:**

```tsx
// User message — solid indigo with amber accent line
className={cn(
  'rounded-2xl px-4 py-3',
  'bg-primary/90 text-primary-foreground',
  'border-l-2 border-secondary',  // amber accent line
)}

// Assistant message — glass surface
className={cn(
  'rounded-2xl px-4 py-3',
  'glass-surface',
  'border border-border/40',
)}
```

#### 4c — Refresh `chat-input.tsx`

| Element | Change |
|---|---|
| Container | Keep `glass-surface rounded-3xl` but add indigo-tinted shadow on focus-within. Indent from screen edges with `mx-4`. |
| Textarea | Increase font to `text-base`, increase min-height to 44px (touch target), add subtle border that appears on focus. |
| Voice button | Move to the left (RTL: right) side. Keep animation but change recording state from red to amber (`--secondary` bg + amber glow rings) — less alarming, matches new palette. |
| Send button | Gradient bg (indigo → amber gradient) instead of solid primary. Softer disabled state (opacity 40%, no color shift). Add haptic-like scale animation (0.95 → 1.0). |
| Cancel (streaming) | Keep destructive bg but add a tooltip label. |

#### 4d — Refresh `suggested-prompts.tsx`

| Element | Change |
|---|---|
| Layout | 2-column grid on mobile (was horizontal scroll). Auto-wrapping flex on desktop. |
| Cards | Glass surface with hover scale 1.02. Add indigo left border accent (RTL: right) on hover. |
| Icon | Change from `Sparkles` to `Lightbulb` or `MessageCircle` — clearer affordance. |
| Animation | Staggered entrance with spring (keep existing, solid). |

#### 4e — Refresh markdown rendering

| Change | Detail |
|---|---|
| Prose width | Cap at `max-w-[65ch]` inside message bubbles for readable line length |
| Code blocks | Add rounded corners (`rounded-xl`), match dark bg with indigo tint (`#1e1e2e` → `#131325`), add language label above block |
| Tables | Add `overflow-x-auto` wrapper, strip `react-markdown` default table styles, use Tailwind table utilities |
| Links | Open in new tab (`target="_blank"`), underline on hover, use secondary (amber) color |

#### 4f — Consolidate bayan primitives

Replace `components/bayan/button.tsx`, `input.tsx`, `card.tsx`, `skeleton.tsx` with re-exports from `components/ui/` where identical, or remove where unused. This eliminates the duplicate component tree issue.

### Chat stage file list

| File | Action |
|---|---|
| `components/bayan/bayan-ai-screen.tsx` | Major refactor — extract MessageList, clean up props, update styling |
| `components/bayan/chat-message.tsx` | Bubble redesign, timestamp, copy on hover, streaming indicator, selection overlay |
| `components/bayan/chat-input.tsx` | Visual refresh, gradient button, amber voice, focus shadow |
| `components/bayan/message-list.tsx` | **New** — extracted from bayan-ai-screen |
| `components/bayan/suggested-prompts.tsx` | Grid layout, accent border on hover |
| `components/bayan/markdown-renderer.tsx` | Prose width, code block styling, table wrapper, link handling |
| `components/bayan/empty-state.tsx` | Sync with new color tokens, update prompt grid spacing |
| `components/bayan/voice-input-button.tsx` | Amber recording state instead of red |
| `components/bayan/button.tsx` | Remove or re-export from `components/ui/button` |
| `components/bayan/input.tsx` | Remove or re-export from `components/ui/input` |
| `components/bayan/card.tsx` | Remove or re-export from `components/ui/card` |
| `components/bayan/skeleton.tsx` | Remove or re-export from `components/ui/skeleton` |

### Deliverable check
- [ ] Chat sends and receives messages without regression
- [ ] Streaming works end-to-end
- [ ] Voice recording toggle works with new amber styling
- [ ] Selection mode + delete/copy works
- [ ] Search within chat highlights and navigates
- [ ] Markdown renders correctly (code, tables, links, images)
- [ ] Empty state + loading skeleton + error state all render correctly
- [ ] `npm run test` passes

---

## Stage 5 — Polish & Verification

**Goal:** Catch edge cases, ensure consistency, verify accessibility.

### Checklist

- [ ] **Visual sweep** — visit every route (`/`, `/explore`, `/discover`, `/library`, `/bayan`, `/profile`, `/book/[id]`, `/reader`, `/admin`, `/reviews`, `/requests`, `/billing`, `/design-system`) and confirm:
  - No broken layouts
  - New colors applied consistently
  - Typography weights render correctly (especially Arabic 900 weight)
  - Glassmorphism unaffected
  - Dark mode + light mode both work
- [ ] **Accessibility** — run through key screens:
  - Tab navigation order
  - Focus rings visible (use `outline-ring/50` from globals.css)
  - Color contrast check for amber accent on dark bg (target 4.5:1+)
  - `prefers-reduced-motion` respected (framer-motion `useReducedMotion` or `@media`)
- [ ] **Font loading** — confirm Cairo (all weights), Reem Kufi (700-900), Geist Mono all load without FOIT/FOUT
- [ ] **Responsive** — check 375px, 768px, 1024px viewport widths on changed screens
- [ ] **Run full test suite** — `npx vitest run`
- [ ] **Run lint** — `npm run lint`

---

## Rollback Plan

If any stage causes issues:
1. Each stage touches a small, documented set of files
2. Git diff shows exactly what changed per stage
3. To rollback a single stage: `git checkout -- <files>` for that stage's file list
4. Full rollback: `git checkout HEAD -- app/globals.css app/layout.tsx lib/motion.ts components/`
