---
title: Test Prestudy — Technical Specification
type: feature-tech
status: in-progress
prose_page: ./test-prestudy.md
last_updated: 2026-12-04
dependencies:
  - "services/prestudy.py (payload, drill rule, on-demand exercises, evidence, follow-ups, daily-session plan)"
  - "routes/tests/prestudy.py (GET payload, GET exercises on demand, POST session / evidence / admit-overflow / produce)"
  - "static/js/prestudy/prestudy.js (page, drill rule twin, on-demand exercise loader)"
  - "services/exercise_content/store.py (select_columns, hydrate; ADR-049)"
  - "exercises, tests, questions, dim_word_senses, user_vocabulary_knowledge, user_calibration_state, prestudy_sessions, prestudy_followups"
breaking_change_risk: medium
open_questions:
  - "OPEN (pending migration): the SQL bundle `prestudy_plan_inputs` (used by `prestudy.plan_for_tests` through `services/optional_rpc.call_bundle`) still reads ANY calibration mode for `ability_zipf` (live body has no `ucs.mode = 'definition'` filter, checked 2026-11-23). `migrations/prestudy_plan_inputs_definition_mode.sql` (adds the filter; rollback file present) is written and NOT applied. Until it is applied the daily-session plan (RPC path) and the prestudy page / Python fallback path (definition-mode only) can disagree for a learner whose only ability row is another mode. Live check 2026-11-23: `user_calibration_state` has one non-null ability, a ja pronunciation-mode row (the migration header reports 5.49; value not re-read), and no definition-mode ability; so that one learner is planned with the pronunciation ability on the RPC path and with the default 5.0 on the Python path."
---

# Test Prestudy — Technical Specification

This page started with the ADR-049 change to how the page loads ladder exercises (2026-11-17,
TASK-1021/1025). The other endpoints are summarised from the prose page's "Implementation"
sections; their full behaviour is documented there and in the code docstrings.

## Architecture Overview

```
GET /test/<slug>/prestudy                       templates/test_prestudy.html + prestudy.js
  └─ GET /api/tests/<id>/prestudy               services.prestudy.build_prestudy_payload
       batch 1 (run_parallel): questions.sense_ids, ability_zipf, linked senses (words +
                               glosses), knowledge rows, has_exercises (row ids only)
       drill = drill_sense_ids(linked, senses, knowledge, ability) ∩ has_exercises
       batch 2 (run_parallel): question-only senses + their knowledge, drill exercise content
  └─ GET /api/tests/<id>/prestudy/exercises?sense_ids=…   on demand, ≤ 20 senses per call
  └─ POST …/prestudy/session | …/evidence | …/admit-overflow | …/produce   (unchanged)
```

Exercise content is loaded **only for the senses the word prime drills** (owner decision
2026-11-17, ADR-049 open question 1). This is a product change (it applied in every
read mode while those existed; since TASK-1031 content is only read from the files). It cuts
the request's content fan-out from every
linked sense (zh p90 126, max 306) to the drill set, which stays under the store's 160-sense
per-call cap.

## Knowledge prior: `_ability_zipf` (changed 2026-11-23)

`services/prestudy.py::_ability_zipf(db, user_id, language_id) -> float` reads
`user_calibration_state.ability_zipf` filtered to `mode = MODE_DEFINITION` (`'definition'`, from
`services/calibration_service.py`) and returns `DEFAULT_ABILITY_ZIPF` (5.0) when there is no such row, the
value is NULL or the read fails (logged at INFO). Only the definition mode measures word knowledge; a
pronunciation ability measures reading, so other modes never feed this prior. Used by
`build_prestudy_payload` (page payload) and by `plan_for_tests` when the SQL bundle is absent. The SQL twin
(`prestudy_plan_inputs`) lacks the filter until the pending migration is applied (frontmatter open question).

## Database Impact

Reads only (see [[database/schema.tech]]):

- `exercises`: `has_exercises` reads `word_sense_id` of active rows of the prime-renderable
  types (`EXERCISE_FIELDS`) for the linked senses, paged (`fetch_all`, 200 senses per `in_`).
  Drill content: `store.select_columns('id, word_sense_id, exercise_type, {content},
  ladder_level')` — i.e. `'id, word_sense_id, exercise_type, content_version, ladder_level'`
  (`exercises.content` was dropped on 2026-11-19) — for the drill senses only, then one
  `store.hydrate(rows, language_id=<test language>)` before `group_exercises` (no `db` argument since 2026-11-19). The rows
  carry no `language_id`, so the test's language must be passed: `_load_exercises(db, ids)`
  without it serves nothing (both callers pass it).
- `tests`, `questions`, `dim_word_senses` (+ `dim_vocabulary`), `user_vocabulary_knowledge`,
  `user_calibration_state`: unchanged.

No new table, column or index. Request count: two concurrent batches, as before; a test with
question-only senses calls `_load_senses` / `_load_knowledge` twice (once per batch).

## API / RPC Surface

### `GET /api/tests/<identifier>/prestudy`
- **Purpose:** everything the prestudy page needs for one test.
- **Auth:** `jwt_required`; the test must be active (`_find_test_for_prestudy`, slug then uuid).
- **Returns:** `{status, test, questions: [{sense_ids}], senses, knowledge, exercises,
  has_exercises, gloss_language_id, ability_zipf}`; with `?mode=followup` also
  `followup_sense_ids`, `attempt_id`, `primed_sense_ids`.
  - `exercises`: `{"<sense_id>": [{id, type, group, level, c}]}` for the **drill senses only**
    (at most `MAX_EXERCISES_PER_TYPE` = 2 per type, fields trimmed by `trim_exercise`).
  - `has_exercises`: sorted `[sense_id, …]` of every linked sense with at least one active row of
    a prime-renderable type. Built from row ids, never from content, so a Storage miss cannot
    hide a sense's exercises.
- **Errors:** 404 unknown/inactive test; 400 follow-up mode without an attempt.
- **Never returns** question text, choices or answers.

### `GET /api/tests/<identifier>/prestudy/exercises?sense_ids=11,12,…` (new, TASK-1021)
- **Purpose:** exercises of words that joined the drill set on the page ("I don't know this"),
  or of drill words the payload lacked.
- **Arguments:** `sense_ids` — comma-separated, deduplicated in order. 400 unless 1–20 distinct
  tokens (`prestudy.MAX_ON_DEMAND_SENSES` = 20, checked before any DB read). Tokens that are not
  ASCII digits, or not in `tests.vocab_sense_ids`, are silently ignored. Question-only senses are
  not served.
- **Auth:** `jwt_required` + the same active-test lookup as the payload route; 404 for an
  unknown test.
- **Returns:** `{status, sense_ids: [served ids], exercises: {"<sid>": [{id, type, group, level,
  c}]}}` — the payload's `exercises` shape. A served sense with no usable exercise has no key.
- **Side effects:** none. It never queues generation.
- **Service:** `prestudy.on_demand_exercises(db, test, ids) -> (served, exercises)`, which uses the
  same `_load_exercises` (select + one hydrate) as the payload.

### Other prestudy endpoints (unchanged by ADR-049)
`POST …/prestudy/session` (opens a `prestudy_sessions` row), `POST …/prestudy/evidence` (word-test
evidence, exercise attempts with `source='prestudy'`, follow-ups, generation requests),
`POST …/prestudy/admit-overflow`, `POST …/prestudy/produce`. See [[features/test-prestudy]]
"Implementation" and "Workflow completed".

## The drill rule (one rule, two implementations)

`services/prestudy.py::drill_sense_ids(sense_ids, senses, knowledge, ability) -> list[int]` is the
server rule; `static/js/prestudy/prestudy.js` `isDrilled(p, added)` / `drillSenseIds(payload)` is
its client twin. A linked sense is drilled when:

1. it has an entry in the payload's `senses` map (the page ignores a linked sense without one), and
2. its p_known is below `DRILL_MAX_P = 0.75`: the learner's `user_vocabulary_knowledge.p_known`
   when there is a row, otherwise the Zipf prior
   `1 / (1 + exp(-(1.5 × (freq − ability) + ln(0.85/0.15))))`, or 0.3 when `freq` is null.

The client also drills every word the learner added. Both sides replay
`tests/unit/fixtures/prestudy-drill-rule.json`; a Python test checks that the JS constants
(`DRILL_MAX_P`, `MAX_FETCH_SENSES`) match the Python ones. `plan_for_tests` (daily-session plan)
uses the same function. The payload's drill set is `drill_sense_ids(...) ∩ has_exercises`.

## Component Specification (prestudy.js)

- `S.hasEx`: a `Set` of sense ids (strings) from `has_exercises`. An older server without the
  field: the keys of `exercises` are used and nothing is fetched.
- `createExerciseLoader({exercises, hasExercises, usable, url, fetchImpl, batchSize})` (also on
  `window.LinguaPrestudy`):
  - `ensure(sids)`: one GET per batch of up to `MAX_FETCH_SENSES` (20) senses that are in
    `hasExercises`, not loaded, not pending and not failed; never two requests in flight for one
    sense; resolves (never rejects) when every request carrying one of `sids` has settled.
  - A failed request marks its senses failed: no exercises, no retry, one `console.warn`. The
    word stays on the no-exercise path for this visit.
  - `waiting(sids)`, `isPending`, `isLoaded`, `hasFailed`.
- Triggers: "I don't know this" (`toggleAdded`) starts the fetch at once; `buildQuiz` waits for
  pending fetches (body shows `common.loading`, Next disabled); a word added mid-prime is
  appended once its exercises arrive. At page load, drill words in `has_exercises` but missing
  from `exercises` are fetched in the background. The light prime and the follow-up never fetch
  (no exercise stages).
- Counts: the minute estimate and the "has ladder exercises" checks read `has_exercises`. The
  word-list chip shows only for `has_exercises` words and its number is the count of usable
  exercises actually loaded (no chip while a fetch is in flight or after it failed).

## Generation requests

`request_generation` still decides from `senses_with_exercises` (DB row ids). A hydration miss,
or a word whose exercises were never loaded on the page, therefore never queues generation
(tested).

## Key Architectural Decisions

1. **Decision:** load content for the drill set only, plus `has_exercises` for every linked
   sense, with an on-demand endpoint for words added later (owner, 2026-11-17).
   - **Rationale:** prestudy was the largest content fan-out (all linked senses); after ADR-049
     each sense is a Storage file, and the zh p90 test would hit the 160-sense per-call cap.
   - **Alternatives rejected:** hydrate every linked sense and raise the cap (slow cold page,
     still capped); paginate the word list (the prime needs exercises for words the learner
     adds anywhere in the passage).
2. **Decision:** the drill rule lives in one Python function with a JS twin tested against a
   shared fixture.
   - **Rationale:** a drift between the two would leave drill words without exercises (the page
     then fetches them on demand, so the failure is slow, not broken).

See [[decisions/ADR-049-exercise-content-in-storage]] (open question 1).

## Security Considerations

- The on-demand endpoint serves only the test's own linked senses, at most 20 per call, and
  rejects an empty or oversized list before any DB read. It returns trimmed exercise fields, the
  same as the payload; answer keys of ladder exercises were already sent to the page (the prime
  grades on the client).
- Scored question text, choices and answers are never sent.

## Testing Strategy

- `tests/test_exercise_content_prestudy_reader.py`: drill-rule boundaries, payload holds content
  for drill senses only and `has_exercises` for all, endpoint filters foreign ids and caps at 20,
  one hydrate with the language (the real store reading seeded files, and a fake), the select
  string, generation never queued from a hydration miss.
- `tests/unit/prestudy-ondemand.test.js` (vitest): loader batching, dedupe, failure path; the
  shared drill-rule fixture.
- `tests/test_exercise_content_integration.py`: the payload and the on-demand endpoint served
  from the files, cold and warm; only the drill senses' files are read.
- Existing: `tests/test_prestudy.py`, `test_prestudy_session.py`, `test_pagination.py`,
  `test_latency_caching.py` (unchanged).
- TASK-1029 measured Storage-read latency during the cut-over (see
  [[decisions/ADR-049-exercise-content-in-storage]] "Cut-over completed").

## Test submission and word quiz (2026-11-23)

`submit_test_attempt` (`routes/tests/submit.py`) treats an attempt as prestudied when a completed prime for the test exists in the last 6 hours (`find_prestudy_for_attempt`, server-verified); the client flag only counts while `prestudy_sessions` does not exist. It passes `p_prestudied` to `process_test_submission` only when true, and repeats the call without it if PostgREST reports the function missing (PGRST202). Live (checked 2026-11-23): the 9-argument function and `test_attempts.prestudied` exist. That function now grades in one set-based query and reads the rating rows `FOR UPDATE` ([[algorithms/elo-implementation-analysis.tech]]).

The post-test word quiz (`word_quiz`) uses `get_word_quiz_candidates`, which live offers only words with `p_known` between 0.25 and 0.75; a retake can get zero candidates and no quiz. The tiered fallback was never applied (`migrations/word_quiz_retake_fallback_hardened.sql` is pending a decision). See [[features/comprehension-tests.tech]].

## Self-reported known words (ADR-078, 2026-12-04)

Decision and rationale: [[decisions/ADR-078-prestudy-self-reported-known-words]]. Tasks: [[tasklist/prestudy-known-words.tasks]].
Migration `migrations/prestudy_self_report_known.sql` (**applied to the live database 2026-12-04**; rollback file present).

- **Database.** `user_vocabulary_knowledge.self_report_known smallint NOT NULL DEFAULT 0`;
  `prestudy_sessions.marked_known_senses integer[] NOT NULL DEFAULT '{}'`; RPC
  `update_vocabulary_from_self_report_batch(p_user_id uuid, p_language_id smallint, p_sense_ids jsonb)` (service role only):
  one row per sense of that language, `p_known = GREATEST(current, 0.90)`, `status = bkt_status(p_known)`,
  `evidence_count + 1`, `self_report_known + 1`; `word_test_*` untouched. Returns
  `(out_sense_id, out_p_known_before, out_p_known_after, out_status)`. See [[database/schema.tech]].
- **`POST /api/tests/<identifier>/prestudy/known`** (`routes/tests/prestudy.py::mark_prestudy_known`). Body `{sense_ids: [int]}`,
  1 to `prestudy.MAX_KNOWN_PER_CALL` (200) entries, else 400; 404 for an unknown or inactive test. Only the test's senses
  (`test_sense_ids`) are written. Returns `{saved: bool, sense_ids: [written]}`; `saved` is false when the write failed
  (for example the migration is not applied) and the page keeps the marks pending. Side effects: none beyond the row.
  Service: `prestudy.record_self_reported_known` -> `VocabularyKnowledgeService.update_from_self_report_batch` (returns None on
  failure; runs no ladder seeding, flashcards or `bkt_infer_from_frequency`). See [[api/rpcs.tech]].
- **Evidence route.** `metrics.marked_known_sense_ids` (restricted to the test's senses) removes those senses from the word
  evidence, the exercise attempts, the next-day reviews, the generation requests and `intro_drill.admit_prestudy`.
  `complete_session` stores them in `marked_known_senses`; if that column is missing the update is repeated without it.
- **Page (`prestudy.js`).** State `S.knownMarked` (all marks), `S.knownPending` (not yet sent), `S.knownPrev` (Undo).
  `markKnown(sid)` sets `S.know[sid] = max(pNow, KNOWN_P)` (`KNOWN_P = 0.9`, exported), removes the sense from `S.added`, and
  `applyKnownToQuiz` drops its unanswered items and `q.words` entry (a prime with no answer yet is rebuilt). `undoKnown` is
  local, pending marks only. `flushKnown` sends the pending marks: from `go(n)` when n is not 1, at once from a prime mark,
  and on `pagehide` with `keepalive`; an HTTP error or `saved: false` leaves them pending. The dock button `psKnow` shows on
  an unanswered main-prime item (`S.phase === 'prime'`, not follow-up). `S.snapshot` and the plan mode are untouched.
- **Tests.** `tests/test_prestudy_known.py`, `tests/unit/prestudy-known.test.js`.
- **Open:** the browser matrix (`tests/e2e/redesign`) does not yet walk the new buttons.

## Related Pages

- [[features/test-prestudy]] — prose page
- [[decisions/ADR-049-exercise-content-in-storage]] — content in Storage; open question 1
- [[tasklist/exercise-content-storage.tasks]] — TASK-1021, TASK-1025
- [[api/rpcs.tech]] · [[database/schema.tech]]
