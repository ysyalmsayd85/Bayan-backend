# Translation & Vocabulary Learning Feature — Complete Design Specification

**Generated:** August 27, 2026
**Scope:** Reader-embedded translation experience with vocabulary learning system
**Status:** Design specification — not for direct implementation without review

---

## 1. Executive Summary

This document specifies a complete Translation & Vocabulary Learning experience embedded directly within the Bayan Reader. The feature transforms the existing basic translation panel (a transient floating popover that shows translated text) into a comprehensive language-learning system integrated with contextual reading.

**Current state:** The Reader has a basic translation capability — user selects text → clicks "Translate" → a `TranslationPanel` popover shows the translated text with a copy button. Audio pronunciation uses the browser's Web Speech API. There is no vocabulary system, no word saving, no SRS/spaced repetition, no full word details view, and no learning progress tracking.

**Proposed state:** A tap-to-translate interaction that shows an instant Translation Popup with pronunciation, definitions, and save-to-vocabulary. A Details Bottom Sheet for deep word information. A complete Vocabulary system with categories, SRS review states, and daily review workflow. The feature preserves book/sentence context for every saved word and connects reading activity with vocabulary learning.

**Key architectural decisions:**
1. Word-level DOM splitting is required for tap-to-translate (currently paragraphs render as flat text nodes)
2. A new `useVocabularyStore` Zustand store is needed (no vocabulary state exists)
3. A new `lib/api/vocabulary.ts` API module is needed (no vocabulary endpoints exist)
4. The existing `POST /translate` endpoint must be enhanced to return richer data (definitions, part of speech, phonetics)
5. The existing `useTranslation` hook must be extended (currently caches only translated text strings)
6. New feature flag `VOCABULARY` and `TRANSLATION_ENHANCED` should be added
7. Mobile-first: Translation Popup is an inline popover; Details opens as a Bottom Sheet

**No existing vocabulary, SRS, flashcard, or word-bank system exists anywhere in this codebase.**

---

## 2. Current Reader Architecture Findings

### 2.1 Content Rendering

| Aspect | Finding | Evidence |
|--------|---------|----------|
| Text storage | Flat `string[]` — one string per paragraph | `reader-store.ts:22` — `paragraphs: string[]` |
| DOM rendering | `<p>` elements with raw text nodes, no word/sentence splitting | `reader-screen.tsx:536-570` — `renderParagraph` callback |
| Virtualization | `react-virtuoso` for books > 500 paragraphs | `reader-pagination.ts:14` — `VIRTUALIZATION_THRESHOLD = 500` |
| Scroll container | Custom `div` with `overflow-y: auto` and `reader-scroll` class | `reader-screen.tsx:615-644` |
| Pagination | Scroll-based — `scrollTop` mapped to paragraph index → page number | `reader-screen.tsx:405-425` |
| Highlight rendering | `splitTextByHighlights()` creates `<mark>` elements within paragraphs | `lib/utils/highlights.ts:52-66` |
| RTL/LTR | `dir={direction}` on root container; CSS logical properties | `reader-screen.tsx:583`, throughout all sub-components |

### 2.2 Text Selection

| Aspect | Finding | Evidence |
|--------|---------|----------|
| Selection handler | `onMouseUp` + `onTouchEnd` on the reading surface div | `reader-screen.tsx:228-256` |
| Text extraction | `window.getSelection().toString().trim()` | `reader-screen.tsx:236` |
| Position calculation | `getBoundingClientRect()` + `scrollTop` offset for absolute positioning | `reader-screen.tsx:242-252` |
| Anchor computation | `computeAnchorFromRange()` — paragraph index + char offsets | `reader-screen.tsx:79-97` |
| Selection clearing | `window.getSelection()?.removeAllRanges()` | `reader-screen.tsx:258-262` |
| Overlay UI | `HighlightOverlay` — 5 buttons: Highlight, Note, Translate, Listen, Share | `highlight-overlay.tsx:40-60` |
| Selection granularity | Entire selected text (multi-word or single word), no word-level tap detection | `reader-screen.tsx:236` — `selection.toString().trim()` |

### 2.3 Existing Translation System

| Aspect | Finding | Evidence |
|--------|---------|----------|
| API endpoint | `POST /translate` — `{ text, target_language, source_language? }` → `{ translated_text, source_language?, target_language? }` | `lib/api/reader.ts:179-196` |
| Translation hook | `useTranslation()` — in-memory `Map<string, string>` cache | `lib/hooks/use-translation.ts:8,24` |
| Target language | Always the current UI language (from `useLanguage()`) | `lib/hooks/use-translation.ts:15,22` |
| Source language | Always `'auto'` (auto-detect) — no user override | `lib/hooks/use-translation.ts:23` |
| Store state | `TranslationState { selectedText, translatedText, isTranslating, error, sourceLanguage? }` | `lib/stores/reader-store.ts:10-16` |
| UI component | `TranslationPanel` — shows original + translated text + copy button | `components/reader/translation-panel.tsx` |
| Response shape | **Minimal:** only `translated_text`, `source_language?`, `target_language?` — no definitions, no POS, no phonetics, no examples | `lib/api/reader.ts:181-185` |
| Persistence | None — transient state, lost on page refresh or new selection | `reader-store.ts:70` |
| Cache | In-memory only, keyed by `"from:to:text"` | `lib/hooks/use-translation.ts:8` |

### 2.4 Existing Audio System

| Aspect | Finding | Evidence |
|--------|---------|----------|
| API | Browser Web Speech API (`window.speechSynthesis`) — no backend TTS | `lib/hooks/use-audio-pronunciation.ts:54` |
| Language detection | `'ar'` for RTL UI, browser default otherwise — simplistic | `reader-screen.tsx:326` |
| Speed options | 0.5x, 1x, 1.5x, 2x | `lib/hooks/use-audio-pronunciation.ts:3` |
| UI | `AudioControls` — floating bottom bar with play/pause/stop/speed | `components/reader/audio-controls.tsx` |
| Backend TTS | **Does not exist** — only client-side browser TTS | N/A |

### 2.5 Existing State Management

| Store | File | Translation/Audio Related State |
|-------|------|---------------------------------|
| `useReaderStore` | `lib/stores/reader-store.ts` | `translation: TranslationState` — only currently visible translation |
| `useLanguageStore` | `lib/stores/language-store.ts` | `language: LanguageCode` — UI language used as translation target |

### 2.6 Existing API Architecture

- All API calls go through `apiClient` (Axios) with auth interceptors in `lib/api/client.ts`
- Streaming endpoints use `fetchWithAuth()` wrapper
- Error normalization via `ApiError` class with `ErrorCode` enum
- No response caching beyond the in-memory map in `useTranslation`

### 2.7 What Does NOT Exist

| System | Status |
|--------|--------|
| Vocabulary / saved words | **Does not exist** |
| SRS / spaced repetition | **Does not exist** |
| Flashcard system | **Does not exist** |
| Word bank / glossary | **Does not exist** |
| Translation history | **Does not exist** |
| Word-level tap detection | **Does not exist** — paragraphs are flat text nodes |
| Rich translation response (definitions, POS, phonetics) | **Does not exist** — only `translated_text` |
| User-specified source language | **Does not exist** — always auto-detect |
| Backend TTS API | **Does not exist** — uses browser speech synthesis |
| Vocabulary API endpoints | **Do not exist** |
| Vocabulary Zustand store | **Does not exist** |
| Vocabulary feature flag | **Does not exist** |
| i18n keys for vocabulary/learning | **Do not exist** |

---

## 3. Existing Components/Systems That Can Be Reused

| Component/System | File | Reuse For |
|-----------------|------|-----------|
| `Button` (all variants) | `components/ui/button.tsx` | Popup actions, vocabulary buttons, review buttons |
| `Badge` | `components/ui/badge.tsx` | Word difficulty levels, learning status badges |
| `Dialog` | `components/ui/dialog.tsx` | Details view on desktop |
| `Sheet` (bottom/side) | `components/ui/sheet.tsx` | Details bottom sheet on mobile |
| `Input` | `components/ui/input.tsx` | Vocabulary search |
| `Skeleton` | `components/ui/skeleton.tsx` | Loading states for translation, vocabulary |
| `EmptyState` | `components/ui/empty-state.tsx` | Empty vocabulary list |
| `ErrorState` | `components/ui/error-state.tsx` | Translation errors, API errors |
| `Card` | `components/ui/card.tsx` | Vocabulary word cards |
| `DropdownMenu` | `components/ui/dropdown-menu.tsx` | Vocabulary filter/sort dropdown |
| `cn()` utility | `lib/utils.ts` | Class merging throughout |
| `spring`, `fadeUp`, `staggerContainer/Item` | `lib/motion.ts` | Popup/sheet animations |
| `useTranslation()` hook | `lib/hooks/use-translation.ts` | Extend with richer response handling |
| `useAudioPronunciation()` hook | `lib/hooks/use-audio-pronunciation.ts` | Reuse for word pronunciation in popup/details |
| `useLanguage()` hook | `lib/hooks/use-language.ts` | Direction, UI language for translation target |
| `useReaderStore` | `lib/stores/reader-store.ts` | Extend translation state shape |
| `readerApi.translateText()` | `lib/api/reader.ts` | Extend response type, or create new endpoint |
| `HighlightOverlay` pattern | `components/reader/highlight-overlay.tsx` | Base pattern for Translation Popup positioning |
| `TranslationPanel` positioning | `components/reader/translation-panel.tsx` | Existing absolute positioning approach |
| `computeAnchorFromRange()` | `components/reader/reader-screen.tsx:79-97` | Context anchoring for saved vocabulary |
| `NoteComposer` pattern | `components/reader/note-composer.tsx` | Small floating UI pattern |
| `BookPreviewSheet` drag-to-dismiss | `components/explore/book-preview-sheet.tsx` | Bottom sheet pattern for Details |
| `lib/api/client.ts` (apiClient) | `lib/api/client.ts` | All new API calls |
| `lib/feature-flags.ts` | `lib/feature-flags.ts` | Add new feature flags |
| IndexedDB layer | `lib/db/indexed-db.ts` | Potential offline vocabulary cache |
| `lib/i18n/` system | `lib/i18n/` | Add translation keys for all new UI text |

---

## 4. Missing Components/Infrastructure

### 4.1 Must Be Created (NEW)

| Component/System | Purpose |
|-----------------|---------|
| Word-level tap detection | Detect tap/click on individual words within paragraphs |
| `TranslationPopup` | Compact floating popup showing translation + quick actions |
| `WordDetailsSheet` | Bottom sheet (mobile) / panel (desktop) with full word details |
| `PronunciationButton` | Speaker icon with play state in popup and details |
| `VocabularyPage` | Full vocabulary management screen |
| `VocabularyWordCard` | Individual word card in vocabulary list |
| `VocabularyStatsBar` | Learning statistics display |
| `ReviewSessionScreen` | SRS review interface |
| `useVocabularyStore` | Zustand store for vocabulary state |
| `useVocabulary` hook | CRUD operations for vocabulary words |
| `useTranslationEnhanced` hook | Extended translation with definitions, POS, etc. |
| `vocabularyApi` module | API endpoints for vocabulary CRUD + SRS |
| Enhanced `TranslateResponse` | Richer API response type |
| `VOCABULARY` feature flag | Gate the entire vocabulary system |
| `TRANSLATION_ENHANCED` feature flag | Gate enhanced translation popup |
| i18n keys for all new UI | Translation keys in 10 locales |

### 4.2 Must Be Modified (MODIFY)

| Component/File | Change Required |
|---------------|-----------------|
| `reader-screen.tsx` | Add word-level tap handler; replace TranslationPanel with TranslationPopup; add Details sheet integration |
| `renderParagraph` callback | Split paragraph text into word-level `<span>` elements for tap targets |
| `lib/stores/reader-store.ts` | Extend `TranslationState` with richer fields (definitions, POS, phonetics, etc.) |
| `lib/hooks/use-translation.ts` | Extend to handle richer API response; add caching for full translation objects |
| `lib/api/reader.ts` | Extend `TranslateResponse` type (or create new endpoint) |
| `highlight-overlay.tsx` | May be modified to add "Save to Vocabulary" action or redirect to popup |
| `translation-panel.tsx` | Replace with new `TranslationPopup` or significantly extend |
| `lib/i18n/en.json` (and all locales) | Add ~50+ new keys for vocabulary, SRS, word details UI |
| `lib/feature-flags.ts` | Add `VOCABULARY` and `TRANSLATION_ENHANCED` flags |
| `lib/api/constants.ts` | Add `VOCABULARY` storage key if needed |

### 4.3 Backend Dependencies (VERIFY / REQUIRE)

| Endpoint | Status | Required For |
|----------|--------|-------------|
| `POST /translate` (enhanced) | **MODIFY** — must return definitions, POS, phonetics, examples | Rich translation popup |
| `POST /vocabulary` | **NEW** — save word to vocabulary | Save to vocabulary |
| `GET /vocabulary` | **NEW** — list saved vocabulary with filters | Vocabulary page |
| `DELETE /vocabulary/:id` | **NEW** — remove word from vocabulary | Vocabulary management |
| `PATCH /vocabulary/:id` | **NEW** — update learning status, review data | SRS review |
| `GET /vocabulary/stats` | **NEW** — learning statistics | Vocabulary stats |
| `POST /vocabulary/review` | **NEW** — submit SRS review answer | Review session |
| `GET /vocabulary/review/due` | **NEW** — get words due for review | Daily review |

---

## 5. Complete Translation UX Flow

### 5.1 Primary Flow: Read → Tap → Understand → Continue Reading

```
1. User is reading a book (normal Reader state)
2. User taps/clicks on a single word
   → Word gets visual highlight (subtle underline or background)
   → Translation Popup appears immediately near the word
   → Popup shows: word, translation, pronunciation button, part of speech
   → If translation data is not cached, show brief loading skeleton in popup
3. User reads the translation (1-3 seconds)
4. User taps outside the popup OR taps a different word
   → Popup closes, previous highlight removed
   → New word gets highlighted, new popup opens
   → User continues reading
```

### 5.2 Extended Flow: Save to Vocabulary

```
1. Translation Popup is open
2. User taps "Save" (bookmark/book-plus icon) in the popup
   → Icon changes to "Saved" state (filled, green)
   → Toast notification: "Added to vocabulary"
   → Word is saved with full context (book, sentence, position)
3. User can optionally tap "Details" to see full word information
```

### 5.3 Deep Flow: Full Word Details

```
1. Translation Popup is open
2. User taps "Details" (info/chevron-right icon)
   → On MOBILE: Bottom Sheet slides up from bottom
     - Shows full word information
     - User scrolls within the sheet
     - Sheet has drag-to-dismiss
     - Reader remains visible behind semi-transparent backdrop
   → On DESKTOP: Side panel or expanded popup appears
     - Reader remains fully visible and scrollable
3. User reads full details: translations, meanings, examples, context, learning status
4. User can save/unsaved from within details
5. User closes sheet/panel → returns to exact reading position
```

### 5.4 Phrase Selection Flow

```
1. User long-presses and drags to select a multi-word phrase
   → Selection overlay (HighlightOverlay) appears
   → User taps "Translate" in the overlay
   → Translation Popup opens with the full phrase translated
   → Popup shows phrase as a unit, not word-by-word
2. User can tap individual words within the popup's original text
   → Translates the tapped word separately
```

### 5.5 Review Flow

```
1. User navigates to Vocabulary from profile or reader
2. User sees vocabulary dashboard with stats:
   - Total words, words due for review, mastered count
3. User taps "Start Review"
   → Review session shows words one at a time
   → Word appears → user thinks of meaning → taps "Show Answer"
   → Answer revealed with translation + context
   → User rates: Again / Hard / Good / Easy
   → SRS algorithm schedules next review
4. Session ends when all due words reviewed
   → Summary shown: words reviewed, accuracy, streak update
```

---

## 6. Translation Popup Design Specification

### 6.1 Visual Design

The popup replaces the existing `TranslationPanel`. It is a compact floating card.

```
┌─────────────────────────────────┐
│  word/phrase                    │  ← Original text (bold, white)
│  /wɜːrd/  [noun]               │  ← Phonetic + part of speech
│─────────────────────────────────│
│  translation text here          │  ← Translation (white/90)
│─────────────────────────────────│
│  🔊  ♡  ℹ️  📋                  │  ← Actions row: Listen, Save, Details, Copy
└─────────────────────────────────┘
         ▼ (pointer triangle)
```

### 6.2 Positioning Rules

1. **Default:** Position above the selected word, centered horizontally
2. **Overflow top:** If popup would go above viewport top, position below the word
3. **Overflow left/right:** Shift horizontally to stay within viewport
4. **Viewport edges:** Clamp `left` to `[16px, viewport.width - popup.width - 16px]`
5. **Scroll tracking:** Position is absolute within the scroll container (same as existing `TranslationPanel` and `HighlightOverlay` approach using `scrollTop` offset)
6. **RTL:** Popup content flows RTL when `dir="rtl"`, positioning logic is direction-agnostic (uses pixel coordinates)
7. **Virtualized books:** Same absolute positioning within the scroll container; no special handling needed since the container is shared
8. **Keyboard viewport:** On mobile keyboard open, reposition if popup is obscured (listen for `visualViewport.resize`)

### 6.3 Animation

- Enter: `opacity: 0, y: 8, scale: 0.94` → `opacity: 1, y: 0, scale: 1` (duration: 150ms, ease-out)
- Exit: reverse of enter (duration: 100ms)
- Must respect `prefers-reduced-motion: reduce` — skip animation, use instant show/hide

### 6.4 Interaction

- **Tap outside popup:** Close popup, clear word highlight
- **Tap different word:** Close current popup, open new popup for new word
- **Escape key:** Close popup
- **Drag/pinch on reader:** Close popup (scroll starts)
- **Back button (mobile):** Close popup first, then navigate

### 6.5 Loading State

When translation data is not cached:
```
┌─────────────────────────────────┐
│  word/phrase                    │
│  ▓▓▓  ▓▓                       │  ← Skeleton: phonetic + POS
│─────────────────────────────────│
│  ▓▓▓▓▓▓▓▓▓▓▓▓                  │  ← Skeleton: translation
│─────────────────────────────────│
│  🔊  ♡  ℹ️  📋                  │  ← Actions disabled
└─────────────────────────────────┘
```

- Pronunciation, Save, Details buttons are disabled (opacity 0.5) during loading
- Copy button is hidden during loading
- Spinner is NOT shown — skeleton is used for instant perceived performance

### 6.6 Error State

```
┌─────────────────────────────────┐
│  word/phrase                    │
│─────────────────────────────────│
│  ⚠️ Translation unavailable     │  ← Error message
│           [Retry]               │  ← Retry button
└─────────────────────────────────┘
```

---

## 7. Word/Phrase Selection Behavior

### 7.1 Single Word Tap

The current system only detects multi-word selections via `window.getSelection()`. For tap-to-translate on single words, we need word-level DOM boundaries.

**Implementation approach:**

Modify `renderParagraph` in `reader-screen.tsx` to split paragraph text into word-level `<span>` elements:

```tsx
// Current (flat text node):
<p data-paragraph-index={i}>{p}</p>

// Proposed (word-level spans):
<p data-paragraph-index={i}>
  {p.split(/(\s+)/).map((segment, j) => (
    /^\s+$/.test(segment)
      ? segment  // whitespace as-is
      : <span key={j} data-word-index={j} className="cursor-pointer">{segment}</span>
  ))}
</p>
```

**Key constraints:**
- Whitespace must be preserved exactly (spaces, tabs, newlines within paragraphs)
- Word boundaries use `\s+` splitting — works for LTR languages. For CJK languages (Chinese), character-level splitting may be needed: `/(\s+|(?=[\u4e00-\u9fff])|(?<=[\u4e00-\u9fff]))/`
- For Arabic/Urdu, whitespace splitting works but compound words (e.g., "بسم الله") may need phrase-level handling
- The `data-word-index` attribute enables position tracking
- Virtualized rendering: word spans are created at render time within `renderParagraph`, so they work with both virtualized and non-virtualized modes

**Performance consideration:** For very long paragraphs (1000+ characters), word-level splitting creates many DOM nodes. Mitigation:
- Only split the paragraph currently being interacted with (detect tap, then split)
- OR always split but use `will-change: auto` and avoid layout thrashing
- The virtualized list already limits visible DOM nodes to ~50-100 paragraphs

### 7.2 Multi-Word Phrase Selection

When the user selects text spanning multiple words (via long-press + drag):

1. Detect via `window.getSelection()` (existing behavior)
2. If selection spans exactly one word (single `<span>` element), treat as word tap → open TranslationPopup directly
3. If selection spans multiple words, show `HighlightOverlay` with "Translate" action → user taps "Translate" → open TranslationPopup with phrase

**Differentiation logic:**
```typescript
const selection = window.getSelection()
if (selection && !selection.isCollapsed) {
  const range = selection.getRangeAt(0)
  const wordSpans = getWordSpansInRange(range)
  if (wordSpans.length === 1) {
    // Single word: skip overlay, go directly to TranslationPopup
    openTranslationPopup(wordSpans[0].textContent, ...)
  } else {
    // Multi-word: show existing HighlightOverlay with actions
    showHighlightOverlay(...)
  }
}
```

### 7.3 Word Boundary Rules by Language

| Language | Splitting Strategy | Notes |
|----------|-------------------|-------|
| English, Spanish, French, Portuguese | `\s+` | Standard whitespace splitting |
| Arabic, Urdu | `\s+` | But compound prepositions like "في", "من" are single words |
| Hindi, Bengali | `\s+` | Devanagari/Bengali scripts use spaces between words |
| Chinese | Character-level + bigram | No spaces between words; use `/(?:[\u4e00-\u9fff]{1,4}|\s+|(?<=[\u4e00-\u9fff])(?=[^\u4e00-\u9fff])|(?<=[^\u4e00-\u9fff])(?=[\u4e00-\u9fff]))/ ` |
| Russian | `\s+` | Cyrillic whitespace splitting works |

**Implementation:** Create a `splitIntoWords(text: string, language: LanguageCode): string[]` utility that handles language-specific word boundaries.

---

## 8. Details Bottom Sheet Specification

### 8.1 Mobile (< lg breakpoint)

Opens as a `Sheet` with `side="bottom"`, using the existing `Sheet` component from `components/ui/sheet.tsx`.

**Layout:**
```
┌─────────────────────────────────┐
│  ━━━━━━━━━━━━━ (drag handle)    │
│                                 │
│  word /phrase                   │  ← Large, bold
│  /wɜːrd/  noun                  │  ← Phonetic + POS
│                                 │
│  ┌─ Pronunciation ────────────┐ │
│  │  🔊 American  🔊 British  │ │  ← Two pronunciation buttons
│  │  🔊 Slow                  │ │
│  └────────────────────────────┘ │
│                                 │
│  ┌─ Meaning ─────────────────┐  │
│  │  1. Primary definition    │  │
│  │  2. Alternative meaning   │  │
│  │  3. Context-specific      │  │
│  └────────────────────────────┘ │
│                                 │
│  ┌─ Examples ────────────────┐  │
│  │  "Example sentence"       │  │
│  │  Translation of example   │  │
│  └────────────────────────────┘ │
│                                 │
│  ┌─ Context ─────────────────┐  │
│  │  From: Book Title         │  │
│  │  Sentence: "..."          │  │
│  │  Chapter: X, Page: Y      │  │
│  └────────────────────────────┘ │
│                                 │
│  ┌─ Learning Status ─────────┐  │
│  │  Status: [Learning]       │  │
│  │  Reviews: 3 | Streak: 2   │  │
│  │  Next review: Tomorrow    │  │
│  └────────────────────────────┘ │
│                                 │
│  [Save to Vocabulary] [Close]   │  ← Action buttons
│                                 │
└─────────────────────────────────┘
```

**Behavior:**
- `Sheet side="bottom"` with `dir={direction}`
- Drag handle at top for swipe-to-dismiss
- Scrollable content area
- Safe area padding at bottom (for iOS home indicator)
- `onClose` returns user to exact reading position
- Does NOT destroy Reader state (Reader stays mounted underneath)

### 8.2 Desktop (>= lg breakpoint)

Opens as a floating `Dialog` or a side panel positioned to the right (LTR) / left (RTL) of the popup.

**Layout:** Same content as mobile but in a wider panel (max-w-md), with all sections visible without scrolling if content is short.

**Behavior:**
- Modal overlay with semi-transparent backdrop
- Reader remains visible and can be scrolled (non-blocking)
- Close via X button, Escape key, or clicking backdrop
- Focus trapped within the dialog

### 8.3 Sections Detail

#### Word Information Section
| Field | Source | Fallback |
|-------|--------|----------|
| Original word/phrase | User selection | — |
| Translation | API response | "Translation unavailable" |
| Root/base form | API response (if available) | Hidden |
| Part of speech | API response | Hidden |
| Phonetic transcription | API response | Hidden |
| Difficulty/level | API response or computed | "Unknown" |

#### Pronunciation Section
| Field | Source | Notes |
|-------|--------|-------|
| American pronunciation | API response audio URL | If available, show button |
| British pronunciation | API response audio URL | If available, show button |
| Slow pronunciation | API response audio URL or slowed playback | If available, show button |
| Fallback | Browser Web Speech API | Always available as last resort |

**Note:** The existing `useAudioPronunciation` hook uses browser TTS. For the enhanced pronunciation, the API should return audio URLs (pre-recorded or TTS-generated). If no audio URL is available, fall back to browser TTS via the existing hook.

#### Meanings Section
| Field | Source | Notes |
|-------|--------|-------|
| Primary meaning | API response | Always shown |
| Alternative meanings | API response | Shown when multiple |
| Context-specific meaning | API response | Prioritized based on sentence context |

#### Examples Section
| Field | Source | Notes |
|-------|--------|-------|
| Example sentences | API response | Up to 2-3 examples |
| Translated examples | API response | When available |

#### Context Section
| Field | Source | Notes |
|-------|--------|-------|
| Current sentence | Computed from paragraph text + selection offset | Always available |
| Book title | `bookMeta.title` from store | Always available |
| Chapter | Computed from `visibleParagraph` + `chapters[]` | When chapters exist |
| Page | `book.currentPage` from store | Always available |
| Text anchor | `computeAnchorFromRange()` result | For returning to exact position |

#### Learning Status Section
| Field | Source | Notes |
|-------|--------|-------|
| Status | Vocabulary store lookup | New / Learning / Due / Difficult / Mastered |
| Review count | Vocabulary store | Number of completed reviews |
| Streak | Vocabulary store | Consecutive correct reviews |
| Next review date | SRS calculation | When word is next due |
| Last reviewed | Vocabulary store | Timestamp of last review |

---

## 9. Audio/Pronunciation Specification

### 9.1 Architecture

Two-tier pronunciation system:

**Tier 1 (Preferred):** API-provided audio URLs
- Backend returns pre-recorded or high-quality TTS audio for American, British, and Slow variants
- Audio is played via `<audio>` element (standard HTML5 Audio API)
- Can be cached in browser Cache Storage for offline use

**Tier 2 (Fallback):** Browser Web Speech API
- Used when no API audio URL is available
- Existing `useAudioPronunciation()` hook
- Quality varies by browser and OS

### 9.2 Pronunciation Button Behavior

In TranslationPopup:
- Single speaker icon button
- Tap → plays pronunciation at 1x speed
- Tap again → pauses/resumes
- Long press → shows speed options (0.5x, 1x, 1.5x, 2x)

In WordDetailsSheet:
- Three separate pronunciation buttons: American, British, Slow
- Each has independent play state
- Tap to play, tap again to pause

### 9.3 Audio Caching

- Cache pronunciation audio URLs in Cache Storage (not IndexedDB — audio is large)
- Cache key: `pronunciation:${language}:${word}:${variant}`
- Cache TTL: 7 days
- Max cache size: 500 entries (LRU eviction)

### 9.4 Audio Error Handling

- If API audio fails to load, fall back to browser TTS
- If browser TTS unavailable, show disabled state with tooltip "Audio unavailable"
- Never block the popup/sheet on audio failure

---

## 10. Context-Aware Translation Specification

### 10.1 How Context is Captured

When the user selects a word:

1. **Paragraph index:** From `data-paragraph-index` attribute on the `<p>` element
2. **Word position:** From `data-word-index` attribute on the `<span>` element
3. **Full paragraph text:** `paragraphs[paragraphIndex]`
4. **Selected word/phrase:** `selection.toString().trim()`
5. **Sentence extraction:** Split paragraph by sentence boundaries (`.`, `!`, `?`, `۔`, `؟`, `！`) and find the sentence containing the selection
6. **Book metadata:** `bookMeta.title`, `bookMeta.author` from store
7. **Chapter:** Computed from `visibleParagraph` index against `chapters[]` array
8. **Page:** `pages[paragraphIndex]` or computed from scroll position
9. **Anchor:** `computeAnchorFromRange(range)` result for precise position tracking

### 10.2 Sentence Extraction

```typescript
function extractSentence(paragraph: string, selectionStart: number, selectionEnd: number): string {
  // Split by sentence boundaries
  const sentences = paragraph.split(/(?<=[.!?؟！。])\s+/)
  let charCount = 0
  for (const sentence of sentences) {
    const sentenceEnd = charCount + sentence.length
    if (selectionStart >= charCount && selectionEnd <= sentenceEnd) {
      return sentence
    }
    charCount = sentenceEnd + 1 // +1 for the split space
  }
  // Fallback: return the full paragraph
  return paragraph
}
```

### 10.3 Context Sent to API

```typescript
interface TranslationContextRequest {
  text: string
  target_language: string
  source_language?: string
  context?: {
    sentence: string        // The sentence containing the word
    paragraph: string       // Full paragraph for additional context
    book_title?: string     // For context-aware definitions
    book_author?: string    // For additional context
  }
}
```

The backend can use this context to:
- Disambiguate homographs (e.g., "bank" → financial institution vs. river bank)
- Provide context-specific definitions
- Return more accurate translations

---

## 11. Vocabulary System Specification

### 11.1 Data Model

```typescript
interface VocabularyWord {
  id: string                     // UUID
  userId: string                 // Owner
  word: string                   // Original word/phrase
  translation: string            // Translation into target language
  sourceLanguage: LanguageCode   // Language of the word
  targetLanguage: LanguageCode   // Language translated to
  
  // Context
  bookId?: string                // Book it came from
  bookTitle?: string             // Denormalized for display
  sentence?: string              // The sentence where it was found
  paragraphIndex?: number        // Position in book
  page?: number                  // Page number
  anchor?: HighlightAnchor       // Precise text position
  chapterTitle?: string          // Chapter name
  
  // Learning
  status: LearningStatus         // 'new' | 'learning' | 'due' | 'difficult' | 'mastered'
  difficulty: number             // 1-5 scale (for sorting)
  
  // Pronunciation
  phonetic?: string              // Phonetic transcription
  partOfSpeech?: string          // noun, verb, adjective, etc.
  audioUrls?: {
    american?: string
    british?: string
    slow?: string
  }
  
  // SRS Data
  srs: {
    easeFactor: number           // SM-2 ease factor (default: 2.5)
    interval: number             // Days until next review
    repetitions: number          // Number of successful reviews
    nextReview: string           // ISO date of next review
    lastReview?: string          // ISO date of last review
    lastAnswer?: SrsAnswer      // Last answer given
  }
  
  // Metadata
  createdAt: string              // ISO date
  updatedAt: string              // ISO date
  reviewCount: number            // Total reviews
  correctCount: number           // Correct reviews
}

type LearningStatus = 'new' | 'learning' | 'due' | 'difficult' | 'mastered'
type SrsAnswer = 'again' | 'hard' | 'good' | 'easy'
```

### 11.2 Vocabulary Page Layout

```
┌─────────────────────────────────────┐
│  ← Back          Vocabulary         │
│─────────────────────────────────────│
│  🔍 Search words...                 │
│─────────────────────────────────────│
│  ┌── Stats Bar ───────────────────┐ │
│  │ 📚 142  │ 📝 23  │ ✅ 89  │ ⭐ 30 │ │
│  │ Total   │ Due    │Mastered│ New  │ │
│  └─────────────────────────────────┘ │
│                                     │
│  [All] [New] [Learning] [Due] [Difficult] [Mastered]  ← Tabs
│                                     │
│  ┌── Word Card ──────────────────┐  │
│  │  word           [status badge]│  │
│  │  translation                  │  │
│  │  📖 Book Title  📄 p.42      │  │
│  │  ⏰ Next review: Tomorrow     │  │
│  │  [🔊] [📖 Details] [🗑️]     │  │
│  └────────────────────────────────┘  │
│                                     │
│  ┌── Word Card ──────────────────┐  │
│  │  ...                          │  │
│  └────────────────────────────────┘  │
│                                     │
│  [Start Review] ← Fixed bottom CTA  │
└─────────────────────────────────────┘
```

### 11.3 Vocabulary Actions

| Action | Trigger | Behavior |
|--------|---------|----------|
| Save word | "Save" button in TranslationPopup or Details | POST /vocabulary, update local store |
| Remove word | Delete button on word card or in Details | DELETE /vocabulary/:id, update local store |
| Search words | Search input | Client-side filter by word, translation, book title |
| Filter by status | Tab selection | Client-side filter by `status` field |
| Filter by book | Filter dropdown | Client-side filter by `bookId` |
| Filter by language | Filter dropdown | Client-side filter by `sourceLanguage` |
| Sort | Sort dropdown | By date, alphabetically, by status, by next review |
| View details | Tap word card | Open WordDetailsSheet |
| Start review | "Start Review" button | Navigate to ReviewSessionScreen |

### 11.4 API Endpoints

| Method | Path | Request | Response |
|--------|------|---------|----------|
| `POST` | `/vocabulary` | `{ word, translation, sourceLanguage, targetLanguage, bookId?, sentence?, paragraphIndex?, page?, anchor?, phonetic?, partOfSpeech? }` | `VocabularyWord` |
| `GET` | `/vocabulary` | `?status=&bookId=&language=&search=&sort=&page=&limit=` | `{ words: VocabularyWord[], total, stats }` |
| `GET` | `/vocabulary/:id` | — | `VocabularyWord` |
| `PATCH` | `/vocabulary/:id` | `{ status?, difficulty?, srs?: Partial<SrsData> }` | `VocabularyWord` |
| `DELETE` | `/vocabulary/:id` | — | void |
| `GET` | `/vocabulary/stats` | — | `{ total, new: number, learning: number, due: number, difficult: number, mastered: number, reviewedToday: number, streak: number }` |
| `GET` | `/vocabulary/review/due` | `?limit=` | `{ words: VocabularyWord[] }` |
| `POST` | `/vocabulary/review` | `{ wordId, answer: 'again' \| 'hard' \| 'good' \| 'easy' }` | `{ nextReview: string, interval: number, easeFactor: number }` |

---

## 12. SRS/Learning Specification

### 12.1 SM-2 Algorithm (Modified)

The system uses a modified SuperMemo-2 algorithm for spaced repetition:

```typescript
function calculateSrsReview(srs: SrsData, answer: SrsAnswer): SrsData {
  let { easeFactor, interval, repetitions } = srs
  
  switch (answer) {
    case 'again':
      repetitions = 0
      interval = 1  // Review again tomorrow
      easeFactor = Math.max(1.3, easeFactor - 0.2)
      break
    case 'hard':
      repetitions += 1
      interval = Math.max(1, Math.ceil(interval * 1.2))
      easeFactor = Math.max(1.3, easeFactor - 0.15)
      break
    case 'good':
      repetitions += 1
      if (repetitions === 1) interval = 1
      else if (repetitions === 2) interval = 6
      else interval = Math.ceil(interval * easeFactor)
      break
    case 'easy':
      repetitions += 1
      if (repetitions === 1) interval = 4
      else interval = Math.ceil(interval * easeFactor * 1.3)
      easeFactor = easeFactor + 0.15
      break
  }
  
  const nextReview = new Date()
  nextReview.setDate(nextReview.getDate() + interval)
  
  return {
    easeFactor,
    interval,
    repetitions,
    nextReview: nextReview.toISOString(),
  }
}
```

### 12.2 Status Mapping

| Status | Condition | Color |
|--------|-----------|-------|
| `new` | Just saved, never reviewed | Blue |
| `learning` | Reviewed at least once, interval < 7 days | Amber |
| `due` | `nextReview <= now` and status is `learning` | Orange |
| `difficult` | `easeFactor < 1.8` | Red |
| `mastered` | `repetitions >= 5` and `interval >= 30` | Green |

### 12.3 Review Session Flow

```
1. User taps "Start Review" (or "Start" on due words notification)
2. Load due words: GET /vocabulary/review/due?limit=20
3. If no due words: show "All caught up! 🎉" message
4. For each word:
   a. Show word + part of speech (hide translation)
   b. User thinks of meaning
   c. User taps "Show Answer"
   d. Show translation + context (sentence from book)
   e. User taps: Again / Hard / Good / Easy
   f. POST /vocabulary/review with answer
   g. SRS updates, move to next word
5. Session complete:
   - Show summary: "Reviewed 15 words | 80% accuracy"
   - Update gamification (reading streak, check-in)
   - Return to vocabulary page
```

### 12.4 Review UI

```
┌─────────────────────────────────┐
│  Progress: 5/15    [X Close]   │
│  ━━━━━━━━━━━━━━━━░░░░░░░░░░░░  │
│                                 │
│           word                  │  ← Large, centered
│         /wɜːrd/ noun            │  ← Phonetic + POS
│                                 │
│  ┌─────────────────────────────┐│
│  │  "From the book: ..."       ││  ← Context sentence
│  │  Chapter 3, Page 42         ││
│  └─────────────────────────────┘│
│                                 │
│         [Show Answer]           │  ← Tap to reveal
│                                 │
│  (After reveal:)                │
│                                 │
│         translation             │  ← Shown after reveal
│                                 │
│  [Again] [Hard] [Good] [Easy]  │  ← Rating buttons
│                                 │
└─────────────────────────────────┘
```

---

## 13. Data Flow

### 13.1 Word Tap → Translation Popup

```
User taps word <span>
  ↓
handleWordTap(event, wordText, paragraphIndex, wordIndex)
  ↓
Check useVocabularyStore.hasWord(wordText) → show saved state
  ↓
Check useTranslation().cache.get(wordText) → if cached, show immediately
  ↓
POST /translate { text, target_language, context: { sentence, paragraph } }
  ↓
Response: { translated_text, source_language, definitions[], phonetic, part_of_speech, examples[] }
  ↓
Store in translation cache + update reader-store.translation
  ↓
TranslationPopup renders with full data
```

### 13.2 Save Word → Vocabulary

```
User taps "Save" in TranslationPopup
  ↓
POST /vocabulary { word, translation, sourceLanguage, targetLanguage, bookId, sentence, paragraphIndex, page, anchor, phonetic, partOfSpeech }
  ↓
Response: VocabularyWord (full object with SRS defaults)
  ↓
useVocabularyStore.addWord(word)
  ↓
Toast: "Added to vocabulary"
  ↓
Popup updates: Save icon becomes filled/saved state
```

### 13.3 Review Session

```
User taps "Start Review"
  ↓
GET /vocabulary/review/due?limit=20
  ↓
Response: VocabularyWord[]
  ↓
useVocabularyStore.setReviewQueue(words)
  ↓
ReviewSessionScreen renders first word
  ↓
User taps answer → POST /vocabulary/review { wordId, answer }
  ↓
Response: { nextReview, interval, easeFactor }
  ↓
useVocabularyStore.updateWordSrs(wordId, updatedSrs)
  ↓
Move to next word (or end session)
```

---

## 14. Frontend Architecture Changes

### 14.1 New Files

| File | Purpose |
|------|---------|
| `lib/types/vocabulary.ts` | VocabularyWord, LearningStatus, SrsData, SrsAnswer types |
| `lib/api/vocabulary.ts` | All vocabulary API endpoints |
| `lib/stores/vocabulary-store.ts` | Zustand store for vocabulary state |
| `lib/hooks/use-vocabulary.ts` | CRUD operations + SRS review logic |
| `lib/hooks/use-translation-enhanced.ts` | Extended translation with rich response |
| `lib/utils/word-boundaries.ts` | Language-aware word splitting |
| `lib/utils/sentence-extraction.ts` | Extract sentence from paragraph |
| `lib/utils/srs.ts` | SM-2 algorithm implementation |
| `lib/utils/translation-cache.ts` | Persistent translation cache (IndexedDB-backed) |
| `components/reader/translation-popup.tsx` | New Translation Popup component |
| `components/reader/word-details-sheet.tsx` | Mobile bottom sheet for word details |
| `components/reader/word-details-panel.tsx` | Desktop panel for word details |
| `components/reader/pronunciation-button.tsx` | Pronunciation play button |
| `components/reader/review-session.tsx` | SRS review session UI |
| `components/vocabulary/vocabulary-page.tsx` | Main vocabulary screen |
| `components/vocabulary/vocabulary-word-card.tsx` | Individual word card |
| `components/vocabulary/vocabulary-stats-bar.tsx` | Stats display |
| `components/vocabulary/vocabulary-filters.tsx` | Filter/sort controls |

### 14.2 Modified Files

| File | Change |
|------|--------|
| `components/reader/reader-screen.tsx` | Add word tap handler, replace TranslationPanel with TranslationPopup, add Details integration |
| `lib/stores/reader-store.ts` | Extend TranslationState with richer fields |
| `lib/hooks/use-translation.ts` | Handle richer API response, extend cache |
| `lib/api/reader.ts` | Extend TranslateResponse type (or create new endpoint) |
| `lib/feature-flags.ts` | Add VOCABULARY and TRANSLATION_ENHANCED flags |
| `lib/api/constants.ts` | Add VOCABULARY storage key |
| `lib/i18n/en.json` | Add ~50 new keys |
| `lib/i18n/ar.json` (and 8 other locales) | Add ~50 new keys per locale |
| `app/reader/page.client.tsx` | No change (feature flag for VOCABULARY checked at component level) |
| `components/reader/translation-panel.tsx` | Either replace entirely or keep as legacy fallback |

---

## 15. Backend/API Requirements

### 15.1 Enhanced Translation Endpoint

**Current:** `POST /translate` → `{ translated_text, source_language?, target_language? }`

**Required:** `POST /translate` → Extended response:

```typescript
interface TranslateResponse {
  translated_text: string
  source_language?: string
  target_language?: string
  
  // NEW fields (all optional — backend may not support all)
  phonetic?: string                    // IPA transcription
  part_of_speech?: string              // noun, verb, adjective, etc.
  definitions?: Definition[]           // Multiple meanings
  examples?: ExampleUsage[]            // Example sentences
  audio_urls?: {
    american?: string                  // URL to American pronunciation audio
    british?: string                   // URL to British pronunciation audio
    slow?: string                      // URL to slow pronunciation audio
  }
  difficulty?: number                  // 1-5 difficulty level
  root?: string                        // Root/base form
  alternatives?: AlternativeMeaning[]  // Other meanings
}

interface Definition {
  meaning: string
  context?: string                     // Context-specific note
  examples?: string[]                  // Short examples
}

interface ExampleUsage {
  sentence: string
  translation?: string
}

interface AlternativeMeaning {
  part_of_speech: string
  meaning: string
  context?: string
}
```

**Backward compatibility:** All new fields are optional. Existing consumers that only use `translated_text` continue to work unchanged.

### 15.2 New Vocabulary Endpoints

See Section 11.4 for full endpoint specification.

### 15.3 Authentication

All vocabulary endpoints require authentication (Bearer token via existing auth interceptor).

---

## 16. Database/Data Model Requirements

### 16.1 Vocabulary Table (Backend)

```sql
CREATE TABLE vocabulary_words (
  id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
  user_id UUID NOT NULL REFERENCES users(id),
  word TEXT NOT NULL,
  translation TEXT NOT NULL,
  source_language VARCHAR(10) NOT NULL,
  target_language VARCHAR(10) NOT NULL,
  
  -- Context
  book_id UUID REFERENCES books(id),
  book_title TEXT,
  sentence TEXT,
  paragraph_index INTEGER,
  page INTEGER,
  anchor JSONB,
  chapter_title TEXT,
  
  -- Learning
  status VARCHAR(20) NOT NULL DEFAULT 'new',
  difficulty INTEGER DEFAULT 1,
  
  -- Pronunciation
  phonetic TEXT,
  part_of_speech VARCHAR(20),
  audio_urls JSONB,
  
  -- SRS
  srs JSONB NOT NULL DEFAULT '{"ease_factor": 2.5, "interval": 0, "repetitions": 0}',
  
  -- Metadata
  created_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
  updated_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
  review_count INTEGER DEFAULT 0,
  correct_count INTEGER DEFAULT 0,
  
  -- Indexes
  CONSTRAINT unique_user_word UNIQUE (user_id, word, source_language)
);

CREATE INDEX idx_vocabulary_user ON vocabulary_words(user_id);
CREATE INDEX idx_vocabulary_status ON vocabulary_words(user_id, status);
CREATE INDEX idx_vocabulary_next_review ON vocabulary_words(user_id, srs->>'next_review');
CREATE INDEX idx_vocabulary_book ON vocabulary_words(user_id, book_id);
```

---

## 17. Caching Strategy

### 17.1 Translation Cache

| Layer | Storage | TTL | Max Size | Eviction |
|-------|---------|-----|----------|----------|
| L1: In-memory Map | `useTranslation` hook | Session | 200 entries | LRU |
| L2: IndexedDB | `lib/db/` new store | 7 days | 1000 entries | LRU by timestamp |
| L3: Backend | POST /translate | N/A | N/A | Server-managed |

**Lookup order:** L1 → L2 → L3 (API call)

### 17.2 Pronunciation Cache

| Layer | Storage | TTL | Max Size |
|-------|---------|-----|----------|
| L1: Browser Cache Storage | Cache API | 7 days | 500 entries |
| L2: Backend | Audio URLs | N/A | N/A |

### 17.3 Vocabulary Cache

| Layer | Storage | TTL | Max Size |
|-------|---------|-----|----------|
| L1: Zustand store | In-memory | Session | Full dataset |
| L2: IndexedDB | `lib/db/` new store | 30 days | Unlimited |
| L3: Backend | API | N/A | N/A |

**Sync strategy:** On app load, fetch from API → update local stores. On mutations, optimistic update local → API → rollback on failure. This matches the existing optimistic CRUD pattern in `use-reader.ts`.

---

## 18. Error Handling

| Error | User Experience | Technical Handling |
|-------|----------------|-------------------|
| Translation unavailable | Popup shows "Translation unavailable" + Retry button | Set `error: 'translation_unavailable'` in state |
| Network failure | Popup shows "Check your connection" + Retry button | Catch network error, set error state |
| Audio unavailable | Pronunciation button shows disabled state with tooltip | Check `speechSynthesis` availability |
| Unsupported language | Popup shows "Translation not available for this language" | Check against supported language list |
| Invalid selection | No popup shown; existing selection behavior continues | Validate selection length (1-200 chars) |
| Very long selection (>200 chars) | Truncate in popup, show "Phrase too long" | Clamp to first 200 characters |
| API timeout | Popup shows timeout error + Retry | 10s timeout, then error state |
| Rate limit | Popup shows "Too many requests, please wait" | 429 response handling |
| Auth failure | Redirect to login (existing behavior) | 401 response handling from apiClient |
| Missing dictionary data | Popup shows translation only, hides missing sections | Check each field before rendering |
| Vocabulary save failure | Toast: "Could not save word" + revert UI | Optimistic update with rollback |
| Review submit failure | Toast: "Could not save review" + retry | Optimistic update with rollback |

**Critical rule:** Errors must NEVER break the Reader. The user must always be able to continue reading regardless of translation/vocabulary failures.

---

## 19. Loading States

| State | UI | Notes |
|-------|-----|-------|
| Translation loading | Skeleton in popup (shimmer rectangles) | No spinner — skeleton is faster perceived |
| Word details loading | Skeleton in bottom sheet | Full skeleton layout matching details sections |
| Vocabulary list loading | BookCardSkeleton pattern (existing) | Use existing `BookGridSkeleton` adapted for word cards |
| Review session loading | Centered spinner | Brief, only on initial load |
| Pronunciation loading | Speaker icon with subtle pulse animation | Only when audio URL is being fetched |
| Saving word | Button shows mini spinner, text changes to "Saving..." | Brief, usually < 500ms |
| SRS calculation | Immediate (client-side) | No loading state needed |

---

## 20. Mobile UX

### 20.1 Key Mobile Considerations

1. **Touch targets:** Minimum 44x44px for all interactive elements (WCAG 2.5.5)
2. **Bottom sheet pattern:** Details view uses `Sheet side="bottom"` with drag-to-dismiss
3. **Safe areas:** Respect `env(safe-area-inset-bottom)` for iPhone home indicator
4. **Keyboard handling:** Reposition popup when virtual keyboard appears (listen to `visualViewport.resize`)
5. **Haptic feedback:** Subtle vibration on word tap (if `navigator.vibrate` available)
6. **Scroll behavior:** Close popup on scroll start, preserve scroll position
7. **Long press:** On mobile, single tap = select word; long press + drag = multi-word selection
8. **Bottom nav clearance:** Ensure popup/sheet don't overlap with `BottomNav`

### 20.2 Mobile Interaction Map

| Gesture | Action |
|---------|--------|
| Tap on word | Open TranslationPopup for that word |
| Tap outside popup | Close popup |
| Long press + drag | Select phrase → HighlightOverlay → Translate action |
| Tap "Details" in popup | Open WordDetailsSheet (bottom) |
| Swipe down on sheet | Dismiss sheet (drag-to-dismiss) |
| Scroll while reading | Close popup if open |
| Tap back button | Close popup → close sheet → navigate |

---

## 21. Desktop UX

### 21.1 Key Desktop Considerations

1. **Mouse hover:** No hover-to-translate (too intrusive) — must click
2. **Keyboard shortcuts:** Ctrl/Cmd+T with selection → translate; Escape → close
3. **Side panel:** Details view opens as a floating dialog panel, not bottom sheet
4. **Reader visibility:** Popup and details panel should not block reading
5. **Cursor:** Word-level spans get `cursor: pointer` to indicate tappability
6. **Text selection:** Existing drag-to-select still works for multi-word phrases

### 21.2 Desktop Interaction Map

| Input | Action |
|-------|--------|
| Click on word | Open TranslationPopup |
| Click outside popup | Close popup |
| Drag to select text | HighlightOverlay → Translate action |
| Click "Details" | Open WordDetailsDialog (floating panel) |
| Click backdrop | Close details dialog |
| Escape | Close popup → close dialog |
| Ctrl/Cmd+T with selection | Translate selected text |

---

## 22. RTL/LTR Requirements

### 22.1 Directional Behavior

| Element | RTL Behavior | LTR Behavior |
|---------|-------------|-------------|
| TranslationPopup | `dir="rtl"`, content flows right-to-left | `dir="ltr"`, content flows left-to-right |
| Popup positioning | Same pixel-based positioning (direction-agnostic) | Same |
| Popup pointer triangle | Points down from popup (same in both) | Same |
| WordDetailsSheet | Sheet opens from correct side; content RTL | Sheet opens from correct side; content LTR |
| Word tap detection | Word spans use same `\s+` splitting (RTL words are space-separated) | Same |
| Pronunciation buttons | Icons stay in same order; text aligns RTL | Icons stay in same order; text aligns LTR |
| Vocabulary page | Full RTL layout | Full LTR layout |
| Review session | RTL text, buttons flip order | LTR text, buttons normal order |

### 22.2 CSS Approach

All new components use `dir={direction}` from `useLanguage()` and CSS logical properties:
- `ms-` / `me-` instead of `ml-` / `mr-`
- `ps-` / `pe-` instead of `pl-` / `pr-`
- `start-*` / `end-*` for positioning
- `text-start` / `text-end` for text alignment

---

## 23. Accessibility Requirements

### 23.1 Keyboard Navigation

| Key | Action |
|-----|--------|
| Tab | Move focus between popup buttons |
| Enter/Space | Activate focused button |
| Escape | Close popup/details |
| Arrow keys | Navigate within review session |
| Ctrl/Cmd+T | Translate selected text (desktop) |

### 23.2 Screen Reader

- TranslationPopup: `role="tooltip"` or `role="dialog"` with `aria-label="Translation"`
- WordDetailsSheet: `role="dialog"` with `aria-modal="true"` and title
- Pronunciation buttons: `aria-label="Listen to American pronunciation"` etc.
- Learning status badges: `aria-label="Status: Learning"` (not color-only)
- Review buttons: `aria-label="Rate as Hard"` etc.

### 23.3 Focus Management

- On popup open: Focus moves to popup container
- On popup close: Focus returns to the word that was tapped
- On details open: Focus moves to details sheet/panel
- On details close: Focus returns to the popup (if still open) or the word

### 23.4 Touch Targets

- All buttons: minimum 44x44px (`min-h-11 min-w-11`)
- Word tap areas: Natural word width, minimum 24px height for line height

### 23.5 Reduced Motion

- All framer-motion animations respect `prefers-reduced-motion: reduce`
- Use `data-reduced-motion="true"` attribute check (existing pattern)
- Popup appears/disappears instantly when reduced motion is preferred

### 23.6 Color

- Never rely solely on color for learning status (use icon + text + color)
- Sufficient contrast ratio: 4.5:1 for text, 3:1 for large text
- Focus indicators visible in both light and dark themes

---

## 24. Performance Requirements

### 24.1 Metrics

| Metric | Target |
|--------|--------|
| Translation popup open (cached) | < 50ms |
| Translation popup open (API call) | < 500ms (with skeleton) |
| Word tap detection | < 16ms (one frame) |
| Details sheet open | < 200ms |
| Vocabulary page load | < 300ms |
| Review session start | < 200ms |
| Memory overhead (vocabulary store) | < 5MB for 1000 words |

### 24.2 Optimization Strategies

1. **Word splitting:** Only split paragraphs that are currently visible (virtualized list already handles this)
2. **Translation cache:** In-memory Map for instant repeat lookups
3. **Persistent cache:** IndexedDB for cross-session translation caching
4. **Lazy loading:** Details sheet content loaded lazily (popup first, details on demand)
5. **Debounced search:** Vocabulary search debounced at 300ms
6. **Virtualized vocabulary list:** Use `react-virtuoso` for large vocabulary lists (> 100 words)
7. **Code splitting:** Vocabulary page, review session, and details sheet loaded via `React.lazy()`
8. **Bundle size:** New code < 30KB gzipped total

---

## 25. Security Considerations

1. **Input sanitization:** All translated text rendered with `react-markdown` + `rehype-sanitize` (existing pattern from chat)
2. **XSS prevention:** User-generated notes already sanitized; vocabulary words from API are trusted
3. **API authentication:** All vocabulary endpoints use existing Bearer token auth
4. **Rate limiting:** Client-side debounce on translation requests (300ms); backend rate limits apply
5. **Data privacy:** Vocabulary data is user-scoped (backend ensures `user_id` matches authenticated user)
6. **No secrets in client:** Audio URLs from API are pre-signed or public; no API keys in client code

---

## 26. Analytics/Event Tracking

### 26.1 Events to Track

| Event | Properties | When |
|-------|-----------|------|
| `translation_requested` | `{ source_lang, target_lang, word_length, is_phrase, cached }` | Translation popup opens |
| `translation_completed` | `{ source_lang, target_lang, latency_ms, has_definitions }` | Translation data received |
| `translation_error` | `{ error_type, source_lang, target_lang }` | Translation fails |
| `word_saved` | `{ word, source_lang, book_id, has_context }` | Word added to vocabulary |
| `word_removed` | `{ word, source_lang }` | Word removed from vocabulary |
| `details_opened` | `{ word, source_lang }` | Details sheet/panel opens |
| `pronunciation_played` | `{ word, variant, source }` | Audio pronunciation starts |
| `review_started` | `{ word_count }` | Review session begins |
| `review_completed` | `{ words_reviewed, accuracy, avg_time_ms }` | Review session ends |
| `review_answer` | `{ word, answer, interval_before, interval_after }` | Individual review answer |

### 26.2 Integration

- Use existing Sentry breadcrumbs for error tracking
- Use Vercel Analytics `track()` for user interaction events
- No new analytics infrastructure needed

---

## 27. Edge Cases

| Edge Case | Handling |
|-----------|----------|
| User taps same word twice | Toggle: if popup open for that word, close it |
| User taps while translation loading | Cancel previous request, start new one |
| User scrolls while popup open | Close popup (scroll = reading intent) |
| User switches tabs mid-translation | Abort controller cancels pending request |
| Empty word (whitespace only) | Ignore tap, don't show popup |
| Very long word (>50 chars) | Show truncated in popup, full in details |
| Special characters / punctuation | Strip leading/trailing punctuation before translation |
| Emoji selection | Ignore — don't translate emoji |
| Code blocks / URLs in text | Skip word splitting for non-natural-language content |
| Multiple rapid taps (spam) | Debounce: max 1 translation request per 300ms |
| Network goes offline mid-session | Show cached translations, disable new lookups |
| Book content changes (re-extraction) | Vocabulary words stay (they reference by text, not DOM position) |
| User changes target language | Existing vocabulary still shows old translation; new lookups use new language |
| Virtualized paragraph recycled | Word highlight state is ephemeral — popup closes on scroll |
| Concurrent review + reading | Not supported — review is a separate mode/page |
| Vocabulary limit | Soft limit of 5000 words; show warning at 4800 |
| Duplicate word save | Update existing entry's context and timestamp, don't create duplicate |
| Backend returns partial data | Show whatever fields are available, hide missing sections |

---

## 28. Exact Files That Need Modification

| # | File | Lines | Change Type | Description |
|---|------|-------|-------------|-------------|
| 1 | `components/reader/reader-screen.tsx` | 819 | MODIFY | Add word tap handler, integrate TranslationPopup, replace TranslationPanel usage |
| 2 | `lib/stores/reader-store.ts` | 179 | MODIFY | Extend `TranslationState` interface with new fields |
| 3 | `lib/hooks/use-translation.ts` | 50 | MODIFY | Handle richer response, extend cache to store objects |
| 4 | `lib/api/reader.ts` | 208 | MODIFY | Extend `TranslateResponse` type |
| 5 | `lib/feature-flags.ts` | 23 | MODIFY | Add `VOCABULARY` and `TRANSLATION_ENHANCED` |
| 6 | `lib/api/constants.ts` | 123 | MODIFY | Add `VOCABULARY` storage key |
| 7 | `lib/i18n/en.json` | 1513 | MODIFY | Add ~50 new vocabulary/learning keys |
| 8 | `lib/i18n/ar.json` | ~1500 | MODIFY | Add ~50 new Arabic keys |
| 9-16 | `lib/i18n/{zh,hi,es,fr,bn,ru,pt,ur}.json` | ~1500 each | MODIFY | Add ~50 new keys per locale |
| 17 | `components/reader/translation-panel.tsx` | 132 | MODIFY | Either replace with TranslationPopup or keep as legacy fallback |

---

## 29. New Files That Need Creation

| # | File | Purpose | Estimated Size |
|---|------|---------|----------------|
| 1 | `lib/types/vocabulary.ts` | Type definitions | ~80 lines |
| 2 | `lib/api/vocabulary.ts` | API endpoints | ~120 lines |
| 3 | `lib/stores/vocabulary-store.ts` | Zustand store | ~150 lines |
| 4 | `lib/hooks/use-vocabulary.ts` | CRUD + SRS hook | ~200 lines |
| 5 | `lib/hooks/use-translation-enhanced.ts` | Enhanced translation hook | ~120 lines |
| 6 | `lib/utils/word-boundaries.ts` | Word splitting | ~80 lines |
| 7 | `lib/utils/sentence-extraction.ts` | Sentence extraction | ~40 lines |
| 8 | `lib/utils/srs.ts` | SM-2 algorithm | ~60 lines |
| 9 | `lib/utils/translation-cache.ts` | IndexedDB cache | ~100 lines |
| 10 | `components/reader/translation-popup.tsx` | Translation Popup | ~200 lines |
| 11 | `components/reader/word-details-sheet.tsx` | Mobile details | ~250 lines |
| 12 | `components/reader/word-details-panel.tsx` | Desktop details | ~200 lines |
| 13 | `components/reader/pronunciation-button.tsx` | Audio button | ~80 lines |
| 14 | `components/reader/review-session.tsx` | SRS review UI | ~300 lines |
| 15 | `components/vocabulary/vocabulary-page.tsx` | Main vocab screen | ~250 lines |
| 16 | `components/vocabulary/vocabulary-word-card.tsx` | Word card | ~100 lines |
| 17 | `components/vocabulary/vocabulary-stats-bar.tsx` | Stats display | ~80 lines |
| 18 | `components/vocabulary/vocabulary-filters.tsx` | Filter/sort | ~100 lines |

**Total new code: ~2,310 lines across 18 files**

---

## 30. Implementation Dependencies

### Phase 1: Core Translation (Week 1-2)
1. Create `lib/types/vocabulary.ts` — all type definitions
2. Create `lib/utils/word-boundaries.ts` — word splitting utility
3. Create `lib/utils/sentence-extraction.ts` — sentence extraction
4. Modify `lib/api/reader.ts` — extend TranslateResponse type
5. Create `lib/hooks/use-translation-enhanced.ts` — enhanced translation hook
6. Create `components/reader/translation-popup.tsx` — the popup
7. Create `components/reader/pronunciation-button.tsx` — pronunciation button
8. Modify `components/reader/reader-screen.tsx` — integrate word tap + popup
9. Modify `lib/i18n/*.json` — add translation popup keys
10. Add feature flags

### Phase 2: Word Details (Week 2-3)
1. Create `components/reader/word-details-sheet.tsx` — mobile details
2. Create `components/reader/word-details-panel.tsx` — desktop details
3. Wire "Details" action from popup to details view
4. Add i18n keys for details sections

### Phase 3: Vocabulary System (Week 3-4)
1. Create `lib/api/vocabulary.ts` — API endpoints
2. Create `lib/stores/vocabulary-store.ts` — Zustand store
3. Create `lib/hooks/use-vocabulary.ts` — CRUD operations
4. Create `lib/utils/translation-cache.ts` — persistent cache
5. Create `components/vocabulary/vocabulary-page.tsx` — main page
6. Create `components/vocabulary/vocabulary-word-card.tsx` — word card
7. Create `components/vocabulary/vocabulary-stats-bar.tsx` — stats
8. Create `components/vocabulary/vocabulary-filters.tsx` — filters
9. Add "Save to Vocabulary" in TranslationPopup and Details
10. Add i18n keys for vocabulary UI
11. Add route: `/vocabulary` or `/profile/vocabulary`

### Phase 4: SRS Review (Week 4-5)
1. Create `lib/utils/srs.ts` — SM-2 algorithm
2. Extend `lib/hooks/use-vocabulary.ts` — review operations
3. Create `components/reader/review-session.tsx` — review UI
4. Add review entry point in vocabulary page
5. Add gamification integration (streak, check-in)
6. Add i18n keys for review UI

---

## 31. Testing Requirements

### 31.1 Unit Tests

| Test | File | Coverage |
|------|------|----------|
| `splitIntoWords()` | `tests/utils/word-boundaries.test.ts` | All 10 languages, edge cases |
| `extractSentence()` | `tests/utils/sentence-extraction.test.ts` | Various paragraph lengths |
| `calculateSrsReview()` | `tests/utils/srs.test.ts` | All answer types, boundary conditions |
| `useVocabularyStore` | `tests/stores/vocabulary-store.test.ts` | CRUD operations, filtering |
| `vocabularyApi` | `tests/api/vocabulary.test.ts` | All endpoints (mocked) |
| `translationCache` | `tests/utils/translation-cache.test.ts` | Cache hit/miss, eviction |

### 31.2 Component Tests

| Test | File | Coverage |
|------|------|----------|
| `TranslationPopup` | `tests/components/translation-popup.test.tsx` | Render, loading, error, save, details |
| `WordDetailsSheet` | `tests/components/word-details-sheet.test.tsx` | Open, close, content display |
| `VocabularyPage` | `tests/components/vocabulary-page.test.tsx` | List, filter, search, empty states |
| `VocabularyWordCard` | `tests/components/vocabulary-word-card.test.tsx` | Render, actions, status badge |
| `ReviewSession` | `tests/components/review-session.test.tsx` | Flow, answer handling, completion |

### 31.3 Integration Tests

| Test | File |
|------|------|
| Word tap → translation → save flow | `tests/system/translation-flow.test.tsx` |
| Vocabulary CRUD with API | `tests/system/vocabulary-flow.test.tsx` |
| SRS review end-to-end | `tests/system/review-flow.test.tsx` |

### 31.4 E2E Tests

| Test | File |
|------|------|
| Tap word → see translation | `tests/e2e/translation-popup.spec.ts` |
| Save word → see in vocabulary | `tests/e2e/vocabulary-save.spec.ts` |
| Complete review session | `tests/e2e/review-session.spec.ts` |

---

## 32. Acceptance Criteria

### 32.1 Translation Popup

- [ ] Tapping a word opens a Translation Popup within 50ms (cached) or shows skeleton within 100ms
- [ ] Popup shows: original word, phonetic (if available), part of speech (if available), translation
- [ ] Popup has: pronunciation button, save button, details button, copy button
- [ ] Popup is positioned correctly above the word (or below if insufficient space)
- [ ] Popup stays correctly positioned during scroll
- [ ] Popup closes when tapping outside
- [ ] Popup works correctly in RTL and LTR modes
- [ ] Popup works correctly on mobile and desktop
- [ ] Loading state shows skeleton (not spinner)
- [ ] Error state shows error message with retry option
- [ ] Pronunciation button plays audio (API or browser TTS fallback)
- [ ] Save button saves word to vocabulary with context
- [ ] Save button shows saved state after saving
- [ ] Copy button copies translation to clipboard

### 32.2 Word Details

- [ ] "Details" action opens bottom sheet (mobile) or dialog (desktop)
- [ ] Details shows all available information: translation, POS, phonetics, meanings, examples, context, learning status
- [ ] Details sheet has drag-to-dismiss on mobile
- [ ] Details sheet does NOT destroy Reader state
- [ ] User returns to exact reading position after closing details
- [ ] Details works correctly in RTL and LTR

### 32.3 Vocabulary System

- [ ] Vocabulary page shows all saved words with correct data
- [ ] Words can be filtered by: status, book, language
- [ ] Words can be searched by text
- [ ] Words can be sorted by: date, alphabet, status, next review
- [ ] Word cards show: word, translation, book, page, status badge, next review
- [ ] Words can be removed from vocabulary
- [ ] Stats bar shows correct counts
- [ ] Empty state shows when no words saved
- [ ] Vocabulary persists across sessions (backend + IndexedDB)

### 32.4 SRS Review

- [ ] Due words are correctly identified (nextReview <= now)
- [ ] Review session shows words one at a time
- [ ] Answer buttons (Again/Hard/Good/Easy) correctly update SRS data
- [ ] SRS algorithm produces reasonable intervals
- [ ] Session summary shows correct stats
- [ ] Vocabulary status updates after review

### 32.5 Cross-cutting

- [ ] All new text is internationalized (10 languages)
- [ ] All new UI works in RTL mode
- [ ] All interactive elements have 44x44px minimum touch targets
- [ ] All animations respect reduced-motion preference
- [ ] Screen reader labels for all interactive elements
- [ ] No Reader state destruction on popup/details open/close
- [ ] Translation errors never break the Reader
- [ ] Feature flags correctly gate the vocabulary system
- [ ] All new tests pass
- [ ] Build succeeds with no type errors
- [ ] Lint passes with no new warnings

---

*This specification was produced from direct code inspection of the Bayan frontend repository. Every claim about existing systems is supported by file-level evidence. Missing systems are explicitly identified. This document is intended for another agent to execute implementation without ambiguity.*
