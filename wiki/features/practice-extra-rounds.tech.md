---
title: Practice Extra Rounds — Technical Specification
type: feature-tech
status: complete
prose_page: practice-extra-rounds.md
last_updated: 2026-12-23
dependencies:
  - "get_practice_session (RPC)"
  - "get_review_ahead_items (RPC, new)"
  - "PracticeSessionService.new_word_state / _nominate_new_words / _insert_ladder_rows (services/practice/new_word_admission.py; get_extra_round in services/practice/session_assembly.py; see [[features/practice-package.tech]])"
  - "static/js/session/controller.js, static/js/session/tail.js, static/js/session/players/practice.js"
breaking_change_risk: low
---

# Practice Extra Rounds — Technical Specification

## Architecture Overview
```
Practice mode summary → "Keep practising" panel (controller.js)
  Start → queue item {kind:'practice', id:'extra_k', is_extra, is_tail, extra:{reviews,newWords,exclude}}
        → static/js/session/players/practice.js → GET /api/practice/extra
        → PracticeSessionService.get_extra_round
             new words: _admit_extra_new_words → get_practice_session(acquisition), filtered to targets
             reviews:   get_practice_session(maintenance) due items → get_review_ahead_items top-up
        → attempts: POST /api/practice/attempt {session_mode: item.mode, is_tail: true}
  round end → showSummary → panel again (last choice pre-selected)
```

## Database Impact
- New RPC `get_review_ahead_items` (originally `migrations/archive/practice_review_ahead.sql`; canonical body since 2026-11-19: `migrations/exercise_content_drop_column.sql`
  step 3e), service_role only.
  Pool: `user_flashcards` rows for the language with `reps > 0`, excluding senses attempted in
  the last `p_exclude_recent_minutes` and `p_exclude_sense_ids`. Order: `bkt_effective_p_known`
  ascending, then `due_date` ascending. One active exercise per sense, least recently attempted
  first. Reads `exercise_attempts`, `user_flashcards`, `user_vocabulary_knowledge`, `exercises`,
  `dim_exercise_types`.
- Extra new words insert `user_word_ladder` rows (same shape as daily intake).
  `set_new_words_shortfall` is NOT written.
- No new columns. Early reviews only move due dates forward and do not add to the governor's
  backlog, so the planned `is_extra` attempt column was dropped.

## API / RPC Surface
### `GET /api/practice/extra?language_id&reviews=0|1&new_words=0..10&exclude=1,2`
- **Purpose:** one extra round.
- **Arguments:** `reviews` truthy flag; `new_words` 0..`EXTRA_NEW_WORDS_MAX` (10); `exclude`
  comma-separated sense ids (non-digits ignored, max 200). Needs `reviews=1` or `new_words>0`.
- **Returns:** `{items, tail: true, extra: {requested_new_words, new_words_served,
  new_words_admitted, new_words_beyond_quota, reviews_served}, no_content_reason}`.
  Items have the `/api/practice/session` shape, each with its own `mode`.
- **Errors:** 400 on a missing language, `new_words` out of range or an empty choice; 500 on failure.
- **Auth:** `supabase_jwt_required`.
- **Side effects:** may admit up to `new_words` ladder rows past the daily quota.

### `GET /api/study-session` (tail gate)
The tail gate (`_is_main_complete`) is computed over the non-`kind:'test'` items in every mode
(2026-10-29; before that only `scope=practice` did this, so a skipped test hid "Keep going" in the
daily session). `scope=practice` is still sent by the Practice-mode client but no longer changes
the response. The queue, `progress` and `next_index` are unchanged: tests stay required.

### `get_review_ahead_items(p_user_id uuid, p_language_id smallint, p_limit int=10, p_exclude_recent_minutes int=10, p_exclude_sense_ids int[]='{}') → jsonb`
Array of items `{exercise_id, sense_id, exercise_type, family, content_version, ladder_level,
p_known, expected_seconds, mode:'maintenance', review_ahead:true}` (no `content` since the
2026-11-19 cut-over; Python fills it from the files). `p_limit` is clamped to 0..50.

**ADR-049 (TASK-1017 / TASK-1030 / TASK-1031):** the live function has a 6th argument
`p_include_content boolean DEFAULT true` (`LANGUAGE sql VOLATILE`; service_role only; the
5-argument function is gone). Since the cut-over (2026-11-19) the argument is accepted and
ignored: items carry `content_version` and never `content`. Canonical body:
`migrations/exercise_content_drop_column.sql` step 3e (live md5 `4043b817…`, checked 2026-11-19);
the pre-drop `migrations/archive/exercise_content_session_rpcs.sql` is archived. `_extra_review_items` passes
`**store.rpc_content_args()` (always `p_include_content: false`) and `get_extra_round` fills
content with one `store.hydrate` call just before the script variant (see
[[features/practice-engine.tech]] "Exercise content hydration"). `extra.reviews_served` /
`new_words_served` are counted before hydration, so they can overstate when an item is dropped
(no client reads them).

### `GET /api/study-session/word-stats?language_id=L&scope=practice`
Returns `{due_by_type: {ladder: [{ladder_level, exercise_type, words}], flashcards, drill}}` (null when
the read fails) from `practice_due_breakdown(user, language, local date)`. The ladder part counts the first
pick of `ladder_due_exercises`, the list review rounds serve. A ladder or drill word that also has a due card counts once,
so the total equals `due_words` on Today (TASK-1394). Drawn by `static/js/session/due.js` into every
`[data-session-due]` box: on load, and after each round once its saves are done. TASK-1379.

## Service
`PracticeSessionService.get_extra_round(user_id, language_id, reviews, new_words, exclude_sense_ids)`
- New words: `targets = (unstarted_sense_ids + admitted)[:n]`, admitting `n - len(unstarted)`
  through `_nominate_new_words` (same supply gate). `new_words_beyond_quota =
  max(0, len(targets) - max(0, E - started_today))`. Items come from
  `get_practice_session(acquisition, minutes = n × minutes_per_new_word)`, filtered to targets
  and ordered by target order.
- Unstarted targets still in `word_state='new'` (admitted before the new-word drill shipped
  2026-11-10) are moved into intro session 1 first (`_promote_unstarted_to_intro`: update
  `WHERE word_state='new'` with `intro_drill.new_intro_fields(today)`), so every target is
  drilled in the round's `intro_drill` block. Before this, such words skipped the drill and
  appeared only if the acquisition RPC happened to pick them: "5 more words" served 2-3
  (2026-11-13). Safe because `unstarted_sense_ids` only lists never-attempted words.
- New words without a study plan row (`new_word_state` → None): `unstarted` comes from
  `_unstarted_sense_ids` (`ladder_new_word_state`, day start from `plan_timezone`), so words
  already admitted and not started (e.g. prestudy words queued for later, which a missing plan's
  zero quota never releases) are served before any new admission (2026-11-11).
- Reviews: due prestudy next-day reviews first (`_inject_prestudy_followups` into an empty
  holder; `get_session` skips them in tail rounds), then due Maintenance items (fall-through
  acquisition items dropped, one per sense, most overdue first) up to `EXTRA_REVIEW_ITEMS` (10),
  topped up by `get_review_ahead_items`.
- Intro block: a review round carries the due drill reviews (`select_block_rows(due_rows,
  'maintenance', 0)`, sessions 2-4 and quota-bypassing stage-1 rows); a new-word round adds the
  intro rows among its targets. Drill words are removed from the round's items.
  `new_words_served` counts block words among the targets, the rest add to `reviews_served`.
- Both: `_interleave_extras(reviews, new_word_items)`.
- Then script variant, jumbled prep, and `score_breakdown` removed.

## Component Specification
- `static/js/session/tail.js`: `EXTRA_NEW_WORDS_MAX`, `normalizeExtraChoice`, `isRunnableExtraChoice`,
  `extraRequestUrl`, `extraBeyondQuota`, `makeExtraItem`.
- `static/js/session/controller.js`: `studySessionUrl()` adds `scope=practice` in Practice mode;
  `renderExtraPanel` / `startExtraRound`; `persistCompletion` skips `is_extra` items (no
  complete-block; their attempts already credit weekly counters as tail work); in Practice mode
  `showEmpty` goes to the summary card so the panel can show.
- `static/js/session/players/practice.js`: for `is_extra` items, fetch `/api/practice/extra`, credit each attempt
  with the item's own `mode`, and store `served_sense_ids` on the queue item for the next
  round's `exclude`.
- `templates/study_session.html`: `#sessionExtraPanel`. i18n keys `session.extra.*` (en, zh, ja, es).

## Key Architectural Decisions
See [[decisions/ADR-036-open-ended-practice-beyond-budget]].

## Security Considerations
JWT auth required; `new_words` bounded per request; `exclude` parsed as digits only and capped;
the RPC is service_role only with a fixed `search_path`.

## Testing Strategy
- `tests/test_practice_extra_rounds.py`: route validation and forwarding; admission past the
  quota, unstarted words first, per-round cap, beyond-quota count, due-then-ahead reviews,
  round size, interleave, empty round.
- `tests/test_study_session_tail.py`: tail gate ignores open tests (daily and Practice mode); an
  open practice block still hides it.
- `tests/unit/session-tail.test.js`: extra-round helpers.
- Not covered: a SQL test of `get_review_ahead_items` (no local Postgres). Applied live
  2026-11-11 (it had never been applied: every review round logged PGRST202); checked live:
  runs, `anon`/`authenticated` cannot execute.
- 2026-11-11: follow-ups first in the review half, the no-plan unstarted fallback, the drill
  block in review rounds (`tests/test_practice_extra_rounds.py`); the daily queue's
  `intro_reviews` chunk also appears for due prestudy follow-ups alone
  (`tests/test_intro_drill.py`).
- 2026-11-13: legacy unstarted targets promoted to the drill; a 5-word round is one 5-word
  drill block (`tests/test_practice_extra_rounds.py`).
