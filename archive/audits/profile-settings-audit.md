# Profile & Settings — Detailed Audit Report

Generated: 2026-08-26  
Files analyzed: 29  
Total lines: ~3,200

---

## 1. File Inventory

| File | Lines | Purpose | i18n | TypeScript |
|------|-------|---------|------|------------|
| `components/profile/profile-screen.tsx` | 103 | Main profile overview | Yes | Good |
| `components/profile/profile-header.tsx` | 117 | Avatar, name, tier display | Yes | Good |
| `components/profile/settings-screen.tsx` | 241 | Settings orchestrator | Yes | Good |
| `components/profile/preferences-screen.tsx` | 130 | Privacy toggles | Partial | Weak |
| `components/profile/api-keys-screen.tsx` | 213 | API key management | Yes | Good |
| `components/profile/login-history-screen.tsx` | 105 | Login audit log | Yes | Good |
| `components/profile/sessions-screen.tsx` | 226 | Device sessions | Yes | Good |
| `components/profile/activity-timeline.tsx` | 75 | Recent activity | Yes | Good |
| `components/profile/stats-dashboard.tsx` | 102 | Stats grid | Yes | Good |
| `components/profile/settings/accessibility-section.tsx` | 61 | Reduced motion toggle | Partial | Good |
| `components/profile/settings/account-danger-zone.tsx` | 94 | Account deletion | Yes | Good |
| `components/profile/settings/data-permissions-modal.tsx` | 99 | Privacy toggles modal | Yes | Good |
| `components/profile/settings/email-password-modal.tsx` | 277 | Email/password management | Yes | Good |
| `components/profile/settings/fav-categories-modal.tsx` | 95 | Favorite categories | Partial | Good |
| `components/profile/settings/language-section.tsx` | 50 | Language selector | Yes | Good |
| `components/profile/settings/legal-modals.tsx` | 93 | Terms, privacy, contact | Partial | Good |
| `components/profile/settings/notification-prefs.tsx` | 125 | Notification toggles | Yes | Good |
| `components/profile/settings/profile-form-modal.tsx` | 153 | Edit name/avatar/bio | Yes | Good |
| `components/profile/settings/reading-history-modal.tsx` | 98 | Reading history privacy | Yes | Good |
| `components/profile/settings/shared.tsx` | 149 | Section, Row, Modal | Yes | Good |
| `components/profile/settings/theme-section.tsx` | 59 | Theme selector | Yes | Good |
| `components/profile/settings/two-factor-modal.tsx` | 257 | 2FA setup/verify/disable | Yes | Good |
| `lib/hooks/use-profile.ts` | 246 | Profile data hook | No | Good |
| `lib/stores/profile-store.ts` | 82 | Zustand store | No | Excellent |
| `lib/api/profile.ts` | 102 | API client | No | Good |
| `app/profile/page.tsx` | 11 | Server metadata | Indirect | Good |
| `app/profile/page.client.tsx` | 389 | Page orchestrator | Yes | Good |
| `app/profile/loading.tsx` | 31 | Loading skeleton | N/A | N/A |
| `app/profile/error.tsx` | 4 | Error boundary | N/A | N/A |

---

## 2. Component Details

### 2.1 `profile-screen.tsx` — Main Overview
**Purpose:** Renders profile header, navigation cards to settings/sessions/login-history/preferences, stats dashboard, and activity timeline.

**Issues:**
- `NavCard` is defined as an inline component inside the render function — recreated every render. Should be extracted to a top-level `React.memo` component.

### 2.2 `profile-header.tsx` — Avatar & Info
**Purpose:** Displays avatar, name, email, verification badge, membership tier, join date, and edit buttons.

**Issues:**
- `useSubscription()` is called unconditionally even when no subscription UI is rendered. Minor overhead.

### 2.3 `settings-screen.tsx` — Settings Orchestrator
**Purpose:** Manages screen routing (profile, sessions, login-history, preferences, api-keys, notifications, data-export) and all settings modals. This was previously the 1,390-line monolith but has been **successfully decomposed** into ~10 sub-components.

**Issues:**
- **Toast timeout leak:** `showToast` and `showError` use `setTimeout` without cleanup on unmount — potential memory leak if component unmounts while toast is active.
- Hardcoded fallback: `process.env.NEXT_PUBLIC_APP_VERSION || 'v3.2.0'`.

### 2.4 `preferences-screen.tsx` — Privacy Toggles
**Purpose:** Toggle reading history, usage data, personalized ads.

**Issues:**
- `prefs` state is typed as `Record<string, unknown>` — should be a proper interface.
- Hardcoded English error strings: `'Failed to load preferences'`, `'Failed to save preferences'`.
- Back button missing `aria-label`.

### 2.5 `api-keys-screen.tsx` — API Key Management
**Purpose:** List, create, revoke, copy API keys. Shows plaintext key only once after creation.

**Issues:**
- **No confirmation dialog** on `handleRevoke` — one click permanently revokes a key.
- Create form input has no associated `<label>`, only `placeholder`.
- Clipboard errors are silently caught — no user feedback on failure.

### 2.6 `login-history-screen.tsx` — Login Audit Log
**Purpose:** Displays login history with provider icons, success/failure status, IP addresses, timestamps.

**Issues:**
- `failure_reason` is displayed directly — could leak internal error details to users.
- Hardcoded English error string: `'Failed to load login history'`.
- Back button missing `aria-label`.

### 2.7 `sessions-screen.tsx` — Device Sessions
**Purpose:** Device session management with animated list, login history section, revoke/logout-all actions.

**Issues:**
- **Duplicate data fetching:** Login history section duplicates fetching that `login-history-screen.tsx` also does — potential for stale data.
- `framer-motion` `AnimatePresence` with `layout` prop on every `motion.li` causes heavy layout recalculation.
- Login history errors are silently swallowed: `.catch(() => {})`.
- Session revoke button missing `aria-label`.

### 2.8 `activity-timeline.tsx` — Recent Activity
**Purpose:** Vertical timeline of recent user activities (downloads, favorites, orders, reviews, finished books).

**Issues:**
- Uses semantic `<ol>` and `<h2>` with `aria-labelledby` — good accessibility.

### 2.9 `stats-dashboard.tsx` — Stats Grid
**Purpose:** Grid of stat cards with animated entrance.

**Issues:**
- `framer-motion` staggered animation on every stat card — may be excessive for many stats.

---

## 3. Settings Sub-Components

### 3.1 `accessibility-section.tsx` — Reduced Motion
**Purpose:** Toggle reduced motion with localStorage persistence and DOM attribute manipulation.

**Issues:**
- **CRITICAL i18n violation:** Hardcoded Arabic strings on lines 34 and 42: `'تم تفعيل وضع تقليل الحركة'`, `'تم إلغاء وضع تقليل الحركة'`, `'مفعل'`, `'غير مفعل'`. These will not change when language is switched.
- Toggle button missing `aria-pressed` attribute.

### 3.2 `account-danger-zone.tsx` — Account Deletion
**Purpose:** Two-step confirmation modal for account deletion.

**Issues:**
- **Missing accessibility:** Custom modal lacks `role="dialog"`, `aria-modal`, focus trap, and Escape key handler. Does not use the shared `Modal` component from `shared.tsx`.
- **Error swallowing:** `await Promise.resolve(onDeleteAccount?.()).catch(() => {})` — user gets no feedback if deletion fails.
- Backdrop click does not close the modal.

### 3.3 `data-permissions-modal.tsx` — Privacy Settings
**Purpose:** Toggle usage data, personalized ads, reading data sharing.

**Issues:**
- **Redundant save button:** Toggles save immediately on change, but a "Save" button at the bottom just closes the modal — confusing UX.
- **Race condition:** Rapid toggle changes could cause out-of-order API calls with stale rollback values.

### 3.4 `email-password-modal.tsx` — Email & Password
**Purpose:** Change email, link email to OAuth, change password, confirm email with verification code.

**Issues:**
- At 277 lines, this is the largest settings sub-component. The three modes (change email, change password, confirm email) could be split.
- No rate limiting warning for failed verification code attempts.

### 3.5 `fav-categories-modal.tsx` — Favorite Categories
**Purpose:** Category selection modal.

**Issues:**
- **CRITICAL i18n violation:** `ALL_CATEGORIES` array is **hardcoded in Arabic**: `['الذكاء الاصطناعي', 'تطوير الذات', 'روايات', ...]`. These category names will never translate. Should come from the API or use i18n keys.
- Category buttons missing `aria-pressed` attribute.

### 3.6 `legal-modals.tsx` — Terms, Privacy, Contact
**Purpose:** Terms of service, privacy policy, and contact us modals.

**Issues:**
- **CRITICAL i18n violation:** Terms and privacy policy body content is **entirely hardcoded in Arabic** (lines 20-27, 37-43). Only headings are i18n'd.
- Hardcoded email: `'support@bayanlibrary.com'` and `'@bayanlibrary'` — should be configurable.
- No error handling on `navigator.clipboard.writeText()` calls.
- Modal body is a plain `<div>` — no landmark or semantic structure for screen readers.

### 3.7 `notification-prefs.tsx` — Notification Toggles
**Purpose:** Four notification preference toggles.

**Issues:**
- Hardcoded English error string via `window.dispatchEvent`: `'Failed to load notification settings'`.
- Four toggle handlers follow identical pattern (set, try API, catch rollback) — could be abstracted into a generic utility.

### 3.8 `profile-form-modal.tsx` — Edit Name/Avatar/Bio
**Purpose:** Modal for editing name/avatar and bio.

**Issues:**
- Avatar edit button in modal has no `aria-label`.
- Name input has no `maxLength`.
- Avatar image preview doesn't update after upload (no local preview via `URL.createObjectURL`).

### 3.9 `reading-history-modal.tsx` — Reading History Privacy
**Purpose:** Toggle save history, use for recommendations, show activity.

**Issues:**
- Same redundant save button and race condition risk as `data-permissions-modal.tsx`.

### 3.10 `shared.tsx` — Shared Building Blocks
**Purpose:** `SettingsSection`, `Row`, `NavRow`, and `Modal` components.

**Issues:**
- **Modal (good):** Has `role="dialog"`, `aria-modal="true"`, `aria-label`, focus trap, Escape key, and focus restoration. Well-implemented.
- `NavRow` uses a `<button>` but the chevron icon has no text alternative — screen readers hear only "button" without context.

### 3.11 `theme-section.tsx` — Theme Selector
**Purpose:** Light/dark/system theme toggle.

**Issues:**
- Both rows reuse the same `t('settings.theme_hint')` description — confusing.

### 3.12 `two-factor-modal.tsx` — 2FA Lifecycle
**Purpose:** Full 2FA setup (QR code + recovery codes), verify, enable, disable.

**Issues:**
- No `inputMode="numeric"` on 2FA code inputs — mobile users don't get numeric keyboard.
- No `autocomplete="one-time-code"` on verification code inputs.
- Recovery codes displayed in plaintext in DOM — acceptable for setup but visible in devtools.

---

## 4. Hooks & Store

### 4.1 `use-profile.ts` — Profile Data Hook
**Purpose:** Fetches all profile data, provides CRUD operations.

**Issues:**
- **Performance:** `useProfileStoreActions()` calls `useProfileStore` multiple times (lines 87-104), creating a new object reference on every call. Should use a single `useProfileStore` call with a selector.
- Hardcoded English error string: `'Failed to load profile'`.
- `toSession` mapping hardcodes `os: 'linux'` and `location: 'Unknown'` — should come from the API.
- Optimistic updates for `revokeSession`/`revokeAllSessions` have no rollback on API failure.

### 4.2 `profile-store.ts` — Zustand Store
**Purpose:** Profile state management.

**Issues:**
- Not persisted to localStorage — refreshing loses all state (though `useProfile` refetches).

### 4.3 `profile.ts` — API Client
**Purpose:** Profile API endpoints.

**Issues:**
- `membership` field typed as `string | { tenant_id: string; tier: string; limits: Record<string, number> }` — union type requires runtime narrowing.
- No pagination support for activity or sessions.

---

## 5. Page Orchestrator

### 5.1 `page.client.tsx` — 389 lines
**Purpose:** Main profile page — handles screen routing, auth guard, avatar upload, data export, gamification, and all child screen wiring.

**Issues:**
- **New monolith at 389 lines.** Handles too many concerns: screen routing, auth guard, gamification, avatar upload, data export, login history pre-fetching, and all screen wiring.
- **Performance:** `useProfile()`, `useNotifications()`, `useGamification()` all run on every render. Each triggers multiple Zustand subscriptions.
- Hardcoded English fallback strings: `'Checked in!'`, `'Check in'`, `'points'`, `'Recent Check-ins'` (lines 233, 240, 247, 253, 273).
- Auth redirect does not preserve return URL.

### 5.2 `loading.tsx` — Loading Skeleton
**Issues:**
- Skeleton layout (centered, max-w-2xl) doesn't match actual page layout (max-w-4xl with gamification bar) — could cause visible layout shift.

---

## 6. Cross-Cutting Issues

### 6.1 Security

| Issue | Severity | Location |
|-------|----------|----------|
| `failure_reason` shown to users — could leak internal error details | Medium | `login-history-screen.tsx:93` |
| No confirmation on API key revocation — one click permanently revokes | Medium | `api-keys-screen.tsx:58-65` |
| IP addresses displayed in login history | Low (intentional) | `login-history-screen.tsx:92` |
| Recovery codes in plaintext DOM | Low (acceptable for setup) | `two-factor-modal.tsx:128-132` |
| No rate limiting warning on 2FA code attempts | Low | `two-factor-modal.tsx` |
| Hardcoded support email | Low | `legal-modals.tsx:58` |

### 6.2 i18n Violations (Hardcoded Strings)

| File | Lines | Language | Content |
|------|-------|----------|---------|
| `accessibility-section.tsx` | 34, 42 | Arabic | `'تم تفعيل وضع تقليل الحركة'`, `'مفعل'`, `'غير مفعل'` |
| `fav-categories-modal.tsx` | 15 | Arabic | All category names: `['الذكاء الاصطناعي', 'تطوير الذات', ...]` |
| `legal-modals.tsx` | 20-27, 37-43 | Arabic | Full terms of service and privacy policy body text |
| `preferences-screen.tsx` | 27, 48 | English | `'Failed to load preferences'`, `'Failed to save preferences'` |
| `login-history-screen.tsx` | 34 | English | `'Failed to load login history'` |
| `notification-prefs.tsx` | 45 | English | `'Failed to load notification settings'` |
| `use-profile.ts` | 153 | English | `'Failed to load profile'` |
| `page.client.tsx` | 233, 240, 247, 253, 273 | English | `'Checked in!'`, `'Check in'`, `'points'`, `'Recent Check-ins'` |

### 6.3 Accessibility Gaps

| Issue | Files |
|-------|-------|
| Missing `role="dialog"` / focus trap / Escape handler | `account-danger-zone.tsx` |
| Missing `aria-label` on back buttons | `preferences-screen.tsx`, `login-history-screen.tsx` |
| Missing `aria-pressed` on toggle buttons | `accessibility-section.tsx`, `fav-categories-modal.tsx` |
| No `inputMode="numeric"` on 2FA code inputs | `two-factor-modal.tsx` |
| No `autocomplete="one-time-code"` on verification inputs | `two-factor-modal.tsx` |
| Missing `<label>` for API key name input | `api-keys-screen.tsx` |
| `NavRow` chevron has no text alternative | `shared.tsx` |
| Session revoke button missing `aria-label` | `sessions-screen.tsx` |
| Avatar edit button in modal missing `aria-label` | `profile-form-modal.tsx` |
| Modal body content lacks semantic structure | `legal-modals.tsx` |

### 6.4 Performance Issues

| Issue | Location |
|-------|----------|
| `useProfileStoreActions()` creates new reference every render | `use-profile.ts:87-104` |
| Toast `setTimeout` not cleaned up on unmount | `settings-screen.tsx:70-78` |
| `framer-motion` heavy animations on every list item | `sessions-screen.tsx`, `activity-timeline.tsx`, `stats-dashboard.tsx` |
| `page.client.tsx` (389 lines) — too many concerns, multiple Zustand subscriptions | `page.client.tsx` |
| No `React.memo` on `NavCard` | `profile-screen.tsx:25` |
| `useSubscription()` called unconditionally | `profile-header.tsx` |
| No debounce on toggle save handlers | `data-permissions-modal.tsx`, `reading-history-modal.tsx` |

### 6.5 Code Duplication

| Pattern | Files |
|---------|-------|
| Save-on-toggle with rollback-on-error | `data-permissions-modal.tsx`, `reading-history-modal.tsx`, `notification-prefs.tsx` |
| Back button header pattern | `settings-screen.tsx`, `api-keys-screen.tsx`, `sessions-screen.tsx`, `preferences-screen.tsx`, `login-history-screen.tsx` |
| Login history fetch + render | `sessions-screen.tsx` AND `login-history-screen.tsx` |
| Skeleton loading pattern | `preferences-screen.tsx`, `login-history-screen.tsx`, `loading.tsx` |

### 6.6 TypeScript Weaknesses

| Issue | File |
|-------|------|
| `Record<string, unknown>` for preferences state | `preferences-screen.tsx` |
| `membership` union type requires runtime narrowing | `profile.ts`, `use-profile.ts` |
| No generic typing for toggle handler pattern | `notification-prefs.tsx`, `data-permissions-modal.tsx` |

---

## 7. Recommendations

### High Priority
1. **Fix critical i18n violations** — Replace hardcoded Arabic in `accessibility-section.tsx`, `fav-categories-modal.tsx`, and `legal-modals.tsx` with i18n keys.
2. **Add focus trap + Escape to `account-danger-zone.tsx`** — Use the shared `Modal` component from `shared.tsx`.
3. **Add confirmation dialog to API key revocation** in `api-keys-screen.tsx`.
4. **Fix performance issue in `use-profile.ts`** — Use a single `useProfileStore` call with selector instead of multiple calls.

### Medium Priority
5. **Add missing accessibility attributes** — `aria-label` on back buttons, `aria-pressed` on toggles, `inputMode="numeric"` on 2FA inputs, `<label>` on API key input.
6. **Clean up toast timeouts** on unmount in `settings-screen.tsx`.
7. **Stop leaking `failure_reason`** in `login-history-screen.tsx`.
8. **Add `maxLength` to name input** in `profile-form-modal.tsx`.
9. **Abstract toggle handler pattern** — Create a generic `createToggleHandler` utility.
10. **Fix skeleton layout mismatch** in `loading.tsx`.

### Low Priority
11. **Split `email-password-modal.tsx`** into three smaller components.
12. **Split `page.client.tsx`** into smaller focused components.
13. **Remove redundant save buttons** in `data-permissions-modal.tsx` and `reading-history-modal.tsx`.
14. **Fix `NavRow` text alternative** — Add `aria-label` or screen-reader-only text.
15. **Add `React.memo`** to `NavCard` in `profile-screen.tsx`.
16. **Make support email configurable** in `legal-modals.tsx`.
