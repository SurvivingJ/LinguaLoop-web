---
title: Daily Session Runner (`/session`) — Technical Specification
type: page-tech
status: complete
prose_page: study-session.md
last_updated: 2026-12-26
dependencies:
  - "route: `/session` is registered by `web/pages.py::register_pages` (table entry `('/session', 'study_session_page', 'study_session.html')`) → templates/study_session.html"
  - "blueprint: routes/study_session.py (study_session_bp, url_prefix /api/study-session, registered in app.py::_register_blueprints)"
  - "package: services/study_session/ — queue.py (pure composition) and session.py (reads/writes); see [[features/study-session-package.tech]]"
  - "service: services/practice_session_service.py (admit_daily_new_words, new_word_state)"
  - "service: services/test_service.py::get_or_create_daily_load"
  - "RPC: build_daily_session(p_user_id uuid, p_language_id smallint, p_date date)"
  - "table: daily_test_loads (test_ids, daily_session_targets, completed_test_ids, completed_blocks)"
  - "frontend: static/js/session/controller.js + player_registry.js + players/*"
  - "i18n: static/i18n/{en,es,zh,ja}.json (session.*, test_list.*)"
breaking_change_risk: medium
open_questions:
  - "Link `i18n-applytodom-clobbers-defaults` (a working note outside this wiki) in 'Accessibility' resolves to no wiki page (no file at commit 0d345e98); the failure mode is described inline there."
---

# Daily Session Runner (`/session`) — Technical Specification

Prose counterpart: [[pages/study-session]].

## Architecture Overview

```
GET /session ──► web/pages.py (register_pages) ──► templates/study_session.html
                                                        │
                              static/js/session/controller.js (ES module)
                                                        │
                       GET /api/study-session?language_id=L
                                                        │
              routes/study_session.py::get_study_session()   (parse, resolve local "today", call)
                                                        │
              services/study_session/session.py::build_study_session()
                 1. _daily_load_with_intake: test_service.get_or_create_daily_load()
                       (no plan → 409 STUDY_PLAN_REQUIRED; else RPC build_daily_session on first use)
                    then practice_service.admit_daily_new_words(); if it says needs_rebuild,
                    StudyPlanService.rebuild_today() ONCE and the load is read again
                 2. _today_load_row → daily_session_targets, completed_blocks
                 3. _session_reads (concurrent, each as (value, error)): prestudy plans,
                    speed-round availability, intro-due + follow-up counts, mpnw, DT-repair due count
                 4. queue.build_session_queue → queue.apply_prestudy (via _with_prestudy); last: stamp_minutes → fit_day (ADR-093)
                    → with_intro_reviews → with_dt_repair
                 5. _governor_and_tail → governor, tail, tail_queue
                                                        │
                         ordered queue → controller.js
                                │
                     player_registry.getPlayer(item).mount(stage, ctx)
```

The ordering layer is **pure Python** (`services/study_session/queue.py`; it reads nothing from the database), not in the RPC — deliberately, so it can be iterated and unit-tested cheaply (TASK-703 decision). It moved out of `routes/study_session.py` into the package; the route still re-exports the old private names (`_build_practice_chunks`, `_valid_block_ids`, …) for tests. Package map: [[features/study-session-package.tech]].

## API / RPC Surface

### `GET /api/study-session?language_id=<int>`
- **Purpose:** return today's single ordered queue plus resume position.
- **Arguments:** `language_id` (query, required, int; parsed by `parse_language_id`).
- **Errors:** `409 STUDY_PLAN_REQUIRED` when the learner has no plan for the language; `controller.js`
  then opens `/study-plan?language_id=L&next=session|practice`, which returns here once a template is chosen.
- **Returns:**
  ```jsonc
  { "load_date": "YYYY-MM-DD", "language_id": 1, 
    "progress": { "completed": 0, "total": 7 }, "next_index": 0,
    "governor": { "level": "normal", "overdue_words": 0, "overdue_minutes": 0, "threshold_minutes": 0,
                  "new_words_quota": 10, "new_words_effective": 10 } /* null without a plan */,
    "word_stats": null /* or { reviews_due, review_minutes, new_words_target, new_words_started,
                  new_words_left, new_words_minutes } — present from the first load of the day,
                  same arithmetic as `tail` (reviews_due = governor.due_words, 0 if 'practice' is
                  excluded; new_words_left = max(0, min(E - ST, U))) */,
    "tail": null /* or { reviews_left_words, reviews_left_minutes, new_words_left, new_words_left_minutes } */,
    "tail_queue": [] /* optional practice chunks, is_bonus + is_tail, never part of queue/progress */,
    "queue": [
      { "kind": "test", "id": "<uuid>", "slug": "...", "test_type": "listening",
        "title": "...", "elo_rating": 1200, "slot_type": "new|retry|replay",
        "is_completed": false },
      { "kind": "practice", "id": "practice_acq_1", "mode": "acquisition",
        "minutes": 10, "is_completed": false },
      // TASK-714 plannable surfaces — dispatched on `kind`, not `test_type`.
      { "kind": "flashcards", "id": "flashcards_1", "skill": "flashcards",
        "cards": 15, "is_completed": false },
      { "kind": "dual_translation", "id": "dual_translation_1",
        "skill": "dual_translation", "is_completed": false },
      // conditional / bonus kinds added by the queue decorators
      { "kind": "prestudy", "id": "prestudy_<test_id>", "test_id": "<uuid>", "plan_mode": "full|light",
        "minutes_est": 3, "trigger": "auto|retry", "is_completed": false },
      { "kind": "practice", "id": "intro_reviews", "mode": "maintenance", "minutes": 4, "is_completed": false },
      { "kind": "dt_repair", "id": "dt_repair", "items": 3, "is_completed": false },
      { "kind": "speed_round", "id": "speed_round_1", "skill": "speed_round", "is_bonus": true, "is_completed": false }
    ] }
  ```
  `load_date` is the learner's **local** date (ADR-022 / TASK-716), resolved from
  `user_study_plans.timezone` by `services.day_boundary` — not the UTC date.
- **Errors:** `bad_request` on a missing/invalid `language_id`; `server_error` on
  resolver failure.
- **Auth:** `@supabase_jwt_required`.
- **Side effects:** may create today's `daily_test_loads` row via
  `get_or_create_daily_load` (which itself may lazily trigger `compute_weekly_plan`
  on `E_NOWEEK` — TASK-700).

Surface items are emitted from `daily_session_targets.surface_counts`, which the
resolver populates with **hydrated** (not merely budgeted) counts — a flashcards
block with nothing due is reported as a shortfall rather than served as an empty
block. A `daily_test_loads` row written before TASK-714 has no `surface_counts`
key and degrades to no surface items.

### `POST /api/study-session/complete-block`
- **Purpose:** mark one non-test block done for today — a practice chunk
  (TASK-703) or a surface block (TASK-714).
- **Arguments:** `{ language_id: int, block_id: str }` where `block_id` must be in
  `queue.valid_block_ids(targets, extra_ids)` — a chunk id today's targets actually generate
  (`practice_acq_1`, `practice_maint_2`, `flashcards_1`, `dual_translation_1`, …), `speed_round_1`, tail ids
  (`tail_window_ids`), today's `prestudy_<test_id>` ids, `intro_reviews` and `dt_repair`.
- **Returns:** success; idempotent append to `daily_test_loads.completed_blocks`.
- **Errors:** `not_found` when there is no `daily_test_loads` row for today (`NoDailyLoad`); `bad_request` on an unknown / not-today `block_id` (`InvalidBlockId`, message lists the valid ids).
- **Auth:** `@supabase_jwt_required`.
- **Side effects:** for **surface** blocks only, calls
  `record_session_progress(p_kind='surface', p_skill=<flashcards|dual_translation>)`
  so the weekly counter advances. The attempt id is a deterministic uuid5 over
  (user, language, load_date, block_id) — surfaces have no `test_attempts` row,
  and the uuid5 lets the RPC's existing `session_progress_log` dedupe make a
  retried POST a no-op. Practice chunks are **not** credited here: the practice
  service owns their seconds ledger and doing it twice would double-count.
- **Note:** test slots do **not** use this endpoint — they use the pre-existing
  `POST /api/tests/daily-load/complete`.

## Ordering Algorithm

`services/study_session/queue.py::build_session_queue(tests, targets, completed_blocks, user_id, load_date, speed_round_available=False)`
composes the pure helpers below (tests interleaved with practice chunks and Dual Translation items; the 10-card flashcards blocks divided evenly over every gap, i.e. the start, after each test and the end, by `_interleave_flashcards`; then pre-study inserted directly before its test, so a flashcards block never sits between them; then the optional speed round). Determinism is the contract: two GETs must yield identical order.

1. **`_stable_seed(user_id, load_date)`** — `int(sha256(f"{user_id}:{load_date}")[:8], 16)`.
   Seeds a `random.Random` so ordering is fixed per learner per day.

2. **`_round_robin_tests(tests, rng)`** — groups by `test_type` into an `OrderedDict`,
   `rng.shuffle`s only the *group order*, then drains the groups with a deque
   round-robin. Within a type, resolver order is preserved. Because the interleave
   itself is structural, determinism never depends on the RNG — the seed only decides
   which type leads.

3. **`build_practice_chunks(targets, completed_blocks)`** — expands the two base blocks
   in `_PRACTICE_BLOCKS` (`practice_acq` → mode `acquisition` /
   `practice_acquisition_min`; `practice_maint` → `maintenance` /
   `practice_maintenance_min`) via `_chunk_minutes(total, max_chunk=10)`
   (`25 → [10, 10, 5]`), producing ids `{base}_{n}` with per-chunk `is_completed`.

4. **`_interleave_practice(test_seq, chunks)`** — inserts chunk *i* before test index
   `((i+1) · T) // (P+1)`, so P chunks land at roughly even fractions through the T
   tests. A trailing-insert guard handles `idx == total_tests`.

**Invariants:** no two same-type tests adjacent while another type has items; practice
appears mid-session; identical order across GETs; `next_index` still points at the first
incomplete item (`_next_incomplete_index`).

## Component Specification

### `runsheet.js` (ES module, `static/js/session/runsheet.js`) — Today-card run-sheet
The card's title above it is `summaryLine(queue)` in `controller.js`: "1 test · 1 pre-study · 5 practice · 7 left today". It counts the
same items as the sheet (no `is_bonus` tests, unless only those are left); a kind with none is left out.

- **`buildRunSheet({ queue, newWordItems, wordStats, governor, practiceOnly })`** → `{ sections, rows, done, total, minutesLeft }`. Rows: `review`, `learn` (words section), `flashcards`, `prestudy`, `tests`, `dt`, `dt_repair`. Tail, extra and deferred (`is_bonus`) items are never counted. A review/learn row with no planned practice chunk is `optional` and excluded from `done`/`total`/`minutesLeft`; `minutesLeft` is null unless every unfinished planned row has an estimate (`minutes_est` on every item, practice also chunk `minutes`). `learn.held = {quota, target, reviews}` when the review governor gives fewer words than the plan's quota; its sub-line is then `session.sheet.learn_reduced` or `learn_paused`, and a paused day keeps its row.
- **`renderRunSheet(sheet, { t, esc })`** → HTML string for `#sessionRunSheet` (classes `.session-sheet*` in `static/css/redesign/session.css`). i18n keys `session.sheet.*` in all four locales.
- **Controller wiring:** `loadSession` stores `word_stats` / `governor`; `renderStart` calls `paintRunSheet()`, and when items are already done also `refreshWordStats()` (re-GET, repaint only; skipped when the page has no `#sessionRunSheet`). The old per-item seal strip (`#sessionStartItems`) was removed. Tests: `tests/unit/session-runsheet.test.js`, `tests/test_study_session_tail.py` (word_stats cases).

### `controller.js` (ES module, `static/js/session/controller.js`)
- **Module state (`session`):** `languageId`, `queue[]`, `index`, `player`,
  `_completing` (re-entrancy latch).
- **Boot:** `DOMContentLoaded → init()` — reads `localStorage.selectedLanguageId`
  (redirects to `/language-selection` when absent), awaits `LinguaMetadata.load()`,
  then `loadSession()`.
- **`loadSession()`** — `authFetch('/api/study-session?language_id=…')`; throws on
  `!res.ok`; hides the spinner; `showEmpty()` on an empty queue, else `renderStart()`.
- **`runCurrent()`** — skips completed items, destroys the previous player, clears the
  stage, mounts `getPlayer(item)` with `{item, languageId, onComplete, onSkip, frame}`, then
  calls `LinguaI18n.applyToDOM(stage)` — required because `applyToDOM` normally runs
  once at page load, before the stage exists.
- **`persistCompletion(item)`** — POSTs to `/api/tests/daily-load/complete` (tests) or
  `/api/study-session/complete-block` (practice). **Must check `res.ok`**: `authFetch`
  resolves rather than rejects on 4xx/5xx, so a server rejection would otherwise be
  indistinguishable from success.
- **`onItemComplete()`** — guarded by `session._completing`; one silent retry on
  failure, then a toast that warns but still advances (the learner did the work).
- **`onItemSkip()`** — sets `item.skipped = true` and advances **without** marking
  complete, so the item returns on resume.

### Task-mode frame (mobile redesign, 2026-11-16)
See [[pages/app-shell.tech]] and [[decisions/ADR-048-mobile-app-shell]].
- While an item runs the controller calls `LinguaShell.setTaskMode(true)` and
  `LinguaShell.setTaskHeader(headerFor(item))` (title = item type, subtitle = test title, glyph =
  seal); on the start card and summary it calls `setTaskMode(false)` (tab page).
- Layout: `body.ld-task` > `header#ldTaskbar` + `main.ld-main--task` > `#sessionProgress.ld-strip`
  (label `#sessionHeaderLabel`, exercises-left text `#sessionProgressLeft`, dots `#sessionDots`, single-item bar
  `#sessionProgressBar`/`#sessionProgressFill`, count `#sessionProgressCount`) +
  `#sessionSaveStatus` + `#sessionStage.session-stage` (flex column filling the remaining height;
  `overflow-y: auto` only as a fallback). The old `.session-stage { min-height: 50vh }` is gone.
- `mount(container, ctx)` additionally receives optional `ctx.frame = { setHeader, onBack, stage }`;
  players render `.ld-screen > .ld-stage + .ld-dock` and scroll the stage, never the page. `onBack`
  handlers run before the runner's own Back and are removed at teardown.
- Back (`#ldBack`) during a run returns in-page to the Today card (player destroyed, task mode off,
  "Resume session"); during an optional round, to the summary. Href fallback `/session` or
  `/session?mode=practice` (`session.practiceOnly`).
- No runner-level Skip button; a player that allows skipping renders its own control and calls
  `ctx.onSkip()`.
- **Progress reporting ("exercises left", 2026-12-04).** `ctx.frame` also has `progressInStrip` (true in
  practice mode) and `setProgress({ left, words, total, atLeast })`; the controller stores it on
  `item.progress` (cleared when the item starts; ignored from an item no longer on stage) and
  `updateProgressHeader()` renders it — practice mode only: `#sessionProgressLeft` replaces the
  label, dots stay (a bar when the queue has one item), the count reads "Round i of n" over the
  `kind==='practice'` items (blank for one round or a speed round), otherwise done/total as before.
  Snapshot maths and wording live in `static/js/session/progress.js` (`pendingProgress`: rest of
  the list + `retryQueue`, ladder markers uncounted; `atLeast` marks the new-word drill's lower
  bound from `createDrill().exercisesLeft()`). Players: `practice.js` (right answer updates at once,
  a miss after the attempt POST says whether it requeues), `speed_round.js`, `intro_drill.js` via
  `opts.setProgress`. Header right side = `progressEndText(left, correct, answered, inStrip)`:
  accuracy only when the strip carries the count, else "N left · accuracy". i18n keys
  `session.progress_left[_one]`, `session.progress_left_min[_one]`, `session.progress_done`,
  `session.progress_short`, `session.round_of`, `session.words_left[_one]`,
  `session.practice_progress_label`; `intro.progress` is now "New words — {n} left". Tests:
  `tests/unit/session-practice-progress.test.js`, `session-practice-strip.test.js`. See
  [[tasklist/practice-progress-clarity.tasks]].

### Accessibility (TASK-709)
- `#sessionProgress`: `aria-live="polite"`, `data-i18n-aria="session.progress_label"` (practice mode repoints it to `session.practice_progress_label`).
- `#sessionDots`: `role="list"`; each dot `role="listitem"` with
  `aria-label = T('session.dot_label', {type, state})`, built from `itemTypeLabel()`
  and `dotStateLabel()`.
- `showSummary()` renders `<ul class="session-results">` rows (icon, title, type,
  state). Skipped rows differ by **opacity + line-through + amber**, not colour alone.
- `escapeHtml()` guards every interpolated title — they are server-supplied and land in
  both `innerHTML` and an attribute context.
- `data-i18n-aria` is genuinely supported: `static/js/i18n-manager.js:184-187`.
- **i18n contract:** `itemTypeLabel()` resolves `T('test_list.' + test_type)`, so every
  servable `test_type` needs a `test_list.<type>` key in all four locales.
  `test_list.pitch_accent` was missing in all four and was added 2026-08-07 — see
  `i18n-applytodom-clobbers-defaults` (a working note outside this wiki) failure mode.

## Key Architectural Decisions

1. **Decision:** ordering lives in Python (`services/study_session/queue.py`), not in
   `build_daily_session`.
   - **Rationale:** cheap to iterate and unit-test; the RPC stays a *selection* concern.
   - **Alternatives rejected:** ordering inside the RPC — would have made every
     ordering tweak a migration.
2. **Decision:** determinism via a `(user_id, load_date)` hash seed rather than storing
   the order.
   - **Rationale:** stable resume with no extra column and no write on read.
   - **Alternatives rejected:** persisting queue order in `daily_test_loads`.
3. **Decision:** practice chunk ids are synthesised (`practice_acq_1`), validated
   against today's targets rather than stored in a lookup table.
   - **Rationale:** `completed_blocks` is already jsonb; no schema change.
4. **Decision:** completion failure warns but still advances.
   - **Rationale:** blocking a learner who already did the work is worse than a
     possibly-unrecorded slot; the slot simply reappears tomorrow.

## Security Considerations

- Both endpoints require JWT (`@supabase_jwt_required`); all queries scope to `g.user`.
- `block_id` is validated against `queue.valid_block_ids(targets, extra_ids)` — an arbitrary
  string cannot be appended to `completed_blocks`.
- `language_id` goes through `parse_language_id`.
- Server-supplied titles are escaped client-side before entering `innerHTML`/attributes.
- Completion is server-side; a client cannot mark another user's slot done.

## Testing Strategy

- **`tests/test_study_session_ordering.py`** (20 tests) — adjacency, determinism across
  two builds, chunk splitting, interleave positions, `next_index` resume.
- **`tests/test_study_session_tail.py`, `tests/test_plannable_surfaces.py`, `tests/test_prestudy_session.py`** — tail, surface and prestudy queue composition.
- **`tests/test_daily_load_shortfall.py`** — hydration-shortfall WARNING (TASK-702).
- **`tests/test_daily_load_retry_slot.py`** — retry-slot contract (TASK-704).
- **`tests/test_daily_load_fallback_type.py` (since removed)** — legacy fallback type labels (TASK-707).
- **Gaps (explicit):** no automated a11y assertions and no JS unit tests for
  `controller.js`; the ARIA work is verified structurally, not with assistive tech.

## Related Pages

- [[pages/study-session]] — prose counterpart
- [[features/study-session-package]] and [[features/study-session-package.tech]] — the services this page consumes
- [[pages/pages-overview]], [[features/study-plans.tech]], [[features/practice-engine.tech]]
- [[algorithms/daily-session-implementation-analysis.tech]] — findings F1–F16
- [[api/rpcs.tech]], [[database/rpcs.tech]]
