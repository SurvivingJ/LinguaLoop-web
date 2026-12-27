---
title: Flashcards — Technical Specification
type: feature-tech
status: complete
prose_page: ./flashcards.md
last_updated: 2026-12-26
dependencies:
  - "user_flashcards table"
  - "dim_word_senses table"
  - "services/vocabulary/fsrs.py"
  - "services/day_boundary.py (REVIEW_TIMEZONE, review_today; TASK-1211)"
breaking_change_risk: low
---

# Flashcards — Technical Specification

## Database Impact

**Primary table:** `user_flashcards`
- Unique: `(user_id, sense_id)`
- Key columns: `stability`, `difficulty`, `due_date`, `last_review`, `reps`, `lapses`, `state`
- States: `new`, `learning`, `review`, `relearning`

**Indexes:** `idx_uf_user_due` (user_id, language_id, due_date), `idx_uf_user_state`

## API / RPC Surface

Routes are in `routes/flashcards.py` (blueprint `/api/flashcards`). The learner-facing page is `/flashcards`, rendered from the page table in `web/pages.py`.

### `GET /api/flashcards/due`
- **Purpose:** Fetch cards due for review
- **Auth:** JWT required
- **Query:** `language_id`; `limit` (default 500, 1 to 1000). A daily-session block asks for its own number of cards (`players/flashcards.js`), the `/flashcards` page for all
- **Returns:** Array of flashcard objects with word sense details. `next_days` is `[again, hard, good, easy]`, the days until the card returns for each rating (`fsrs.next_gaps`), shown under the rating buttons on the page and in the session player
- **Card fields built at serving**, from the one joined read plus the in-memory gloss pool:
  - `lemma` — `usual_spelling.shown` ([[decisions/ADR-092-japanese-usual-spelling-on-screen]])
  - `definition`, `definition_language_id`, `definition_is_gloss`; `definition_untranslated` is true when the learner's language was wanted and this `(vocab_id, sense_rank)` has no gloss; `main_gloss` is then the gloss of the word's rank-1 meaning, or null. The players label both (`flashcards.main_meaning`, `flashcards.not_translated`)
  - `example_sentence` — the card's own, else the sense's, else empty: only one for which `services/vocabulary/example_sentences.py` `contains_word` is true
  - `audio_url` — stored on the card. `_auto_create_flashcards` copies it from the word's `phonetic_recognition` exercise (`services/vocabulary/word_audio.py`); `scripts/fill_flashcard_audio.py` fills older cards
- **Not returned:** cards whose sense is in `calibration_anchor_blocklist` (an anti-join in the same read). `due_card_count` in `services/study_session/session.py` uses the same filter, and no new card is made for such a sense
- **Not returned either (2026-12-27):** never-reviewed cards of a word rated known (`services/vocabulary/known_cards.py`, [[decisions/ADR-094-stated-level-stands-in-for-ability]]). `due_card_count` subtracts them and `_auto_create_flashcards` skips such words. If the rating cannot be read, every card is shown

### `POST /api/flashcards/review`
- **Purpose:** Submit review result and reschedule card
- **Auth:** JWT required
- **Body:** `{card_id, rating}`; `rating` is 1 again, 2 hard, 3 good, 4 easy. Optional `active_ms` and `client_event_id` credit the study-time ledger (see [[features/weekly-minutes.tech]]).
- **Side effects:** Updates FSRS parameters, recalculates `due_date`
- **Returns:** `next_due`, `new_state`, `stability`, and `next_days` for the updated card: the page repeats a card after "again", with these new times

### Removed endpoints (2026-11-23, TASK-1221)
`GET /api/flashcards/stats`, `POST /api/flashcards/skip` and `GET /api/flashcards/page` were removed: no page, player or script called them. The blueprint now has two routes, `/due` and `/review`. The learner-facing page is `/flashcards` (`web/pages.py`); `/api/flashcards/page` only rendered the same template.

## Session player link (fixed 2026-11-23)

When the daily-session flashcards player cannot load cards (`renderUnavailable` in `static/js/session/players/flashcards.js`), it offers an "Open page" button. It used to link to `/flashcards/page`, which is not a page route (the template route was `/api/flashcards/page`, since removed), so the learner landed on the login page. It now links to `/flashcards`, the real page.

## Review day (TASK-1211)

All FSRS dates use one app-wide review calendar that rolls over at midnight Sydney time (`Australia/Sydney`: UTC+11 in daylight saving, UTC+10 otherwise; owner decision 2026-11-23, "Use Sydney time"). `GET /due` filters `due_date.lte.<review_today_iso()>`, `GET /stats` counts `due_date <= review_today_iso()`, and `POST /review` computes `today = review_today()` once and passes it to `schedule_review(card, rating, today)` and to `last_review`. Configured in `services/day_boundary.py` `REVIEW_TIMEZONE` (Python) and `public.review_today()` (SQL, `migrations/fsrs_review_day_aest.sql`, live). Full reader/writer list, deployment order and the effect on existing cards: [[features/practice-engine.tech]] ("FSRS review day"). Tests: `tests/test_review_day_boundary.py`.

## FSRS Implementation

`services/vocabulary/fsrs.py` implements the published FSRS version 4 formula with its default weights (`data/fsrs/fsrs45_params.json`); SQL `fsrs_schedule_review` is the same (`migrations/fsrs_published_formula.sql`). `tests/test_fsrs_parity.py` compares both with numbers from the authors' package (PyPI `fsrs` 1.0.0). One forgetting curve everywhere, `R = 1 / (1 + days / (9 · stability))`: it sets the interval, scores the answer, and fades word knowledge in `bkt_apply_decay`. Learning and relearning cards use the same memory formula; only their due dates differ (again and hard: tomorrow).
- Calculates new stability based on difficulty, elapsed time, and rating
- Updates difficulty based on response quality
- Computes next review interval from stability
- Exercise attempts and speed rounds rate the card in `AttemptRecordingMixin._apply_fsrs_review`: wrong is Again, right is Good. Speed does not count (TASK-1384); no SQL function rates by speed

## Related Pages

- [[features/flashcards]] — Prose description
- [[features/vocabulary-knowledge]] — BKT integration
