---
title: UI Pages Overview
type: page
status: complete
last_updated: 2026-12-22
open_questions: []
---

# UI Pages Overview

## Purpose

LinguaDojo uses server-rendered Jinja2 templates with vanilla JavaScript for client-side interactivity. Each page is a standalone HTML template served by a Flask route. There is no SPA framework, no client-side router, and no bundler. Our own CSS and JS are minified once when the server starts.

## Navigation and Layout

Every page sits in one app shell ([[pages/app-shell]], [[decisions/ADR-048-mobile-app-shell]]) in
one of three modes:

- **Tab pages** — phones (< 768 px): slim top bar (study-language chip, Report, light/dark toggle) and
  a bottom tab bar: **Today** `/session` · **Practice** `/session?mode=practice` · **Tests** `/tests` ·
  **Me** `/profile`. No hamburger menu, no footer. Wide screens (≥ 768 px): the tabs move into the top
  bar with Calibration, Measure Words (zh) / Counters (ja), Report and the UI-language, theme and
  account menus; the footer returns. These pages scroll normally.
- **Task pages** — one task per screen: Back pill, title/subtitle header, a scrolling stage and a
  pinned action dock; no tabs or top bar; the document never scrolls. `/session` switches into this
  mode at runtime while an item runs.
- **Bare pages** — login and onboarding (`hide_navbar`).

Each row's Notes start with the page's shell mode (*tab*, *task*, *bare*). Everything that left the phone top bar (Study
Plan, Word List, Calibration, drills, Language Selection, DT error profile, theme / appearance /
UI-language pickers, Report, Logout) is linked from the Me page.

## Page Map

All public pages are registered from the `PAGES` table in `web/pages.py` (`register_pages(app)`; `/` and `/logout` redirect to `/login`). All return rendered HTML; data is fetched client-side via the JWT-authenticated `/api/*` endpoints.

| Route | Template | Purpose | Notes |
|-------|----------|---------|-------|
| `/` | (302 → `/login`) | Root redirect | |
| `/login` | `login.html` | Email OTP login | *bare*. Calls `/api/auth/send-otp` + `/api/auth/verify-otp` |
| `/signup` | `login.html` | Same template as login | *bare*. OTP flow with `is_registration=true` |
| `/welcome` | `onboarding.html` | First-time user onboarding ([[pages/onboarding]]) | *bare*. |
| `/language-selection` | `language_selection.html` | Pick target language | *task* (reached from the study-language chip and Me). Reads `/api/metadata` |
| `/tests` | `test_list.html` | Browse ELO-matched test recommendations | *tab* (Tests). Calls `/api/tests/recommended` + `/api/tests/daily-load` |
| `/session` | `study_session.html` | **Daily Session runner** — one ordered, interleaved queue of test slots + practice chunks on a single page, resumable | *tab* (Today; Practice with `?mode=practice`) on the start card and summary, *task* at runtime while an item runs (`LinguaShell.setTaskMode`). Calls `GET /api/study-session` (queue) → per-item players; completion via `POST /api/tests/daily-load/complete` (tests) and `POST /api/study-session/complete-block` (practice chunks). See [[pages/study-session]] |
| `/study-plan` | `study_plan.html` | Per-language weekly plan settings (template, daily minutes, weekday shape, skill overrides) | *task* (from Me). Calls `GET/PUT /api/study-plan`, `POST /api/study-plan/recompute`, `GET /api/study-plan/templates` |
| `/test/<slug>/preview` | `test_preview.html` | Test details before starting (vocab map, etc.) | *task*. Calls `/api/tests/test/<slug>` |
| `/test/<slug>` | `test.html` | Take a comprehension test | *task*; reading/listening player puts its clock in the header's right slot. Calls `/api/tests/test/<slug>` then `/api/tests/<slug>/submit` |
| `/test/<slug>/pinyin` | `test_pinyin.html` | Pinyin tone trainer (Chinese only) | *task*. Calls `/api/tests/test/<slug>` then `/api/tests/<slug>/submit-pinyin` |
| `/test/<slug>/pitch-accent` | `test_pitch_accent.html` | Japanese pitch-accent trainer (Quick + Contour) | *task*. Calls `/api/tests/test/<slug>` then `/api/tests/<slug>/submit-pitch-accent` |
| `/test/<slug>/dictation` | `test_dictation.html` | Listen + type the full transcript | *task*. Calls `/api/tests/test/<slug>` then `/api/tests/<slug>/submit-dictation` |
| `/classifier-drill` | `classifier_drill.html` | Chinese classifier (量词) infinite drill, MC + Typed | *task* (from Me / desktop bar, zh only). Calls `/api/classifier-drill/*` |
| `/grammar-drill`, `/grammar-drill/zh`, `/grammar-drill/ja` | `grammar_drill*.html` | Grammar drills per study language; the plain address sends the browser to its language ([[features/grammar-drills]], [[features/japanese-grammar-drill]]) | *task* (from Practice). Content from static files; progress in localStorage and `/api/grammar-drill/*` |
| `/particle-drill` | `particle_drill.html` | Japanese particle ladder ([[features/particle-drill]]) | *task*, ja only |
| `/conjugation-drill`, `/reading-drill` | `conjugation_drill.html`, `reading_drill.html` | Japanese verb and adjective forms; kanji readings ([[features/japanese-grammar-drill]]) | *task*, ja only |
| `/idiom-trainer`, `/idiom-trainer/zh`, `/idiom-trainer/ja` | `idiom_trainer*.html` | Idioms: 成语 and 四字熟語 ([[features/idiom-trainer]]) | *task* |
| `/dual-translation` | `dual_translation.html` | L1→L2 back-translation practice + graded feedback | *task*. Calls `/api/dual-translation/next` + `/submit` |
| `/dual-translation/profile` | `dual_translation_profile.html` | Ranked error-profile dashboard | *task*, Back = history (from Me). Calls `/api/dual-translation/profile` |
| `/profile` | `profile.html` | ELO summary, history, settings | *tab* (**Me**): also the settings hub on phones — Study Plan, Calibration, Word List, DT error profile, Measure Words / Counters, Language Selection, appearance / theme / UI-language pickers, Report, Logout. Calls `/api/users/elo` + `/api/tests/history` |
| `/test/<slug>/shadowing` | `test_shadowing.html` | Say each line back after the speaker ([[features/shadowing]]) | *task*. Calls `/api/tests/<id>/shadowing`; the voice never leaves the device |
| `/placement` | `placement.html` | Adaptive vocabulary placement ([[features/vocab-placement]]) | *task*. Calls `/api/calibration/placement/*` |
| `/knowledge` | `knowledge.html` | "My vocabulary" report ([[features/knowledge-report]]) | from Me. Calls `/api/knowledge/*` |
| `/root-garden` | `root_garden.html` | The learner's words as a tree ([[features/root-garden]]) | from Me. Calls `/api/knowledge/root-garden` |
| `/manifest.webmanifest` | (built in `web/pages.py`) | Lets a phone install the app (ADR-081) | No service worker |
| `/flashcards` | `flashcards.html` | FSRS review session | *task*. Calls `/api/flashcards/due` + `/api/flashcards/review` |
| `/test/<slug>/prestudy` | `test_prestudy.html` | Test prestudy (word prime before a test) | *task*. See [[features/test-prestudy]] |
| `/word-list` | `word_list.html` | Learner's word list | *task* (from Me / desktop user menu). |
| `/calibration` | `calibration.html` | Vocabulary calibration | *task* (from Me / desktop bar). See [[features/calibration]] |
| `/level-test` | `level_test.html` | Every word of one exam level ([[features/level-test]]; not deployed) | *task* (from the check and My vocabulary). Calls `/api/calibration/level/*` |
| `/counter-drill` | `counter_drill.html` | Japanese counter drill | *task* (from Me / desktop bar, ja only). |
| `/admin/vocab-preview` | `admin_vocab_preview.html` | Per-word exercise spot-check UI | *tab* (base shell; admin). Calls `/api/admin/vocab/word/<sense_id>/preview` |
| `/logout` | (302 → `/login`) | Frontend clears tokens; server-side just redirects | |

## Shared Template

`base.html` — the app shell (since 2026-11-16): tab / task / bare modes, phone top bar and bottom tab bar, desktop top bar, task header (Back pill, title, glyph, end slot) and dock, `#reportModal` / `#nativeLanguageModal` (bottom sheets on phones), shared CSS and JS imports and the `window.LINGUADOJO` global. Task mode is set per page with `{% set task_mode = true %}` and `task_*` / `dock` blocks, or at runtime with `window.LinguaShell`. Full spec: [[pages/app-shell.tech]].

## Client-Side Architecture

- **No SPA framework.** Each page is loaded as a full HTML render; client-side JS uses `fetch()` to talk to `/api/*` endpoints.
- **Auth state**: a remembered device keeps the short-lived access token in `localStorage`, any other in `sessionStorage`; the refresh token is an HttpOnly cookie scripts cannot read ([[decisions/ADR-084-csp-enforced-and-access-token-storage]]). Every API call sends `Authorization: Bearer <token>` through `authFetch` (`static/js/pages/base.js`). The browser never talks to Supabase directly.
- **i18n** lives in `static/i18n/` — JSON dictionaries per locale. The `window.LINGUADOJO` global exposes the current locale and a `t(key)` helper.
- **Audio** for listening tests and L1 vocab exercises is served from `audio.linguadojo.com` (Cloudflare R2). The frontend constructs `audio_url` from the slug if not pre-computed.
- **Themes** are applied before first paint by `static/js/pages/base-head.js` and managed by `window.LinguaTheme` (`static/js/theme-manager.js`): the default "Dojo" palette (light/dark, follows the system unless forced) plus Still Water, Midnight, Sakura, Forest and Inkstone & Vermilion. See [[pages/app-shell]].

## Static Assets

```
static/
├── css/        # styles.css (tokens, six themes, shared .ld-* components, Bootstrap restyle),
│               # redesign/*.css (per-area, loaded on every page), pages/*.css, dt-repair.css
├── js/         # pages/ (one file per page), session/ (daily session runner), seals/, grammar/, particles/, idioms/, prestudy/
└── i18n/       # JSON locale dictionaries
```

`static/js/exercise-renderers.js` is the renderer registry for the 22 exercise types in use — `renderPhonetic`, `renderCloze`, `renderJumbledSentence`, `renderFlashcard`, etc.

## Related Pages

- [[pages/app-shell]] / [[pages/app-shell.tech]] — the shell, navigation, themes and shared components
- [[decisions/ADR-048-mobile-app-shell]] — why the shell is one task per screen
- [[api/rpcs]] — API endpoints called by pages
- [[api/rpcs.tech]] — Full endpoint reference
- [[overview/project.tech]] — Frontend architecture and deployment
