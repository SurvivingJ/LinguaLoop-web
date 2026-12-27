---
title: New-Word Drill — Technical Specification
type: feature-tech
status: complete
prose_page: ./new-word-drill.md
last_updated: 2026-12-26
dependencies:
  - "table: user_word_ladder (new intro_* columns)"
  - "table: exercise_attempts (source column from migrations/prestudy_workflow.sql; new source value 'intro')"
  - "table: user_study_plans.new_words_per_day (default 5 → 10)"
  - "RPC: get_practice_session, ladder_new_word_state, ladder_record_attempt"
  - "service: services/practice/new_word_admission.py (admit_daily_new_words, _admit, _insert_ladder_rows; see [[features/practice-package.tech]])"
  - "service: services/intro_drill.py (state machine, block builder, admit_prestudy, route_untaught, restart_if_demoted)"
  - "service: services/prestudy.py, routes/tests/prestudy.py prestudy evidence route"
  - "RPC: intro_commit_word (live); intro_due_words and intro_complete_session were planned and never built"
  - "client: static/js/session/players/intro_drill.js (engine + player), static/js/prestudy/prestudy.js (reading graders, staged prime UI), static/js/session/controller.js"
  - "service: VocabularyKnowledgeService.update_from_word_tests_batch"
breaking_change_risk: medium
open_questions:
  - "OPEN (known issue, not fixed, recorded 2026-11-23): admission queue A1 (recent-test evidence: `_nominate_new_words` + `_evidence_candidates` in services/practice/new_word_admission.py) has NO veto for words whose `user_vocabulary_knowledge.status` is `known` or `probably_known`. `_evidence_rows` selects rows with status unknown/learning OR word_test_wrong > 0 OR comprehension_wrong > 0, so a known word with repeated recent misses (evidence >= 2, or p_known <= 0.40, or two distinct missed questions) can be admitted. Queue A2 and A2r DO veto known / probably_known (fail closed). [[decisions/ADR-047-basic-word-knowledge-prior]] says such words are vetoed. Owner position: repeated recent misses should override 'known'; ADR-047 is to be amended (by another agent). See [[decisions/ADR-047-basic-word-knowledge-prior]] once amended; until then this page describes the code."
  - "OPEN: the as-built supply-gate behaviour with the drill on (supply read for admitted senses only) is verified in code at commit 0d345e98; whether production runs that code was not checked (deployment of commit 0d345e98 unverified)."
---

# New-Word Drill — Technical Specification

## Implementation notes (as built, 2026-11-10)

Built and live (migration applied 2026-11-10; walked through in the browser with the test
account). Where the build differs from the plan above, **this section wins**:

1. **State:** a new `word_state = 'intro'` instead of new RPCs. Every existing ladder function
   filters `word_state` by an explicit list, so intro rows are invisible to `get_practice_session`,
   `get_ladder_session` and `build_daily_session` with no change to them. Stage logic lives in
   Python (`services/intro_drill.py`); the only SQL change besides columns/CHECKs is
   `ladder_new_word_state` (intro rows are servable; a word counts as started at its first intro
   session entry). Migration: `migrations/new_word_drill.sql`.
2. **Spacing rule:** the required gap is `min(4, active_words − 1)` *at the time each item is
   served* (it shrinks as the block's other words finish) and is sent with every attempt; the
   server clamps it to `0..min(4, n_words − 1)`. A fixed per-block gap made the last 2–3 words of a
   block unable to count anything (found by the shared fixture).
3. **Client:** engine + player in one module, `static/js/session/players/intro_drill.js`, run by
   the practice player (`static/js/session/players/practice.js`) before the regular items whenever the session
   payload has `intro_drill`. Reading graders are reused from `prestudy.js`
   (`window.LinguaPrestudy`), now also loaded on the session page (its `init` returns early when
   the prestudy DOM is absent). Ladder exercises render through `ExRenderers`; types that need
   server grading or preparation (`cloze_typed` exercises, `jumbled_sentence`) are not used.
4. **Posting:** one `POST /api/practice/intro/complete` per finished word (results list of 1–40),
   so a learner who stops mid-block keeps the words already finished. Failed posts retry once and
   are kept in `sessionStorage` for the next session.
5. **Where words are served:** stage 2–4 words (and stage-1 restarts/overloads) in every mode;
   brand-new stage-1 words only in acquisition/auto, within `effective quota − started today`,
   prestudy-queued first. When intro reviews are due and the day has no open maintenance chunk,
   `GET /api/study-session` adds an `intro_reviews` maintenance chunk (Practice mode shows it as
   the day's exercises). Intro words are filtered out of regular practice items (BKT/FSRS reviews
   could otherwise pick them).
6. **Extra rounds:** "new words" in an extra round are served as an intro block (session 1).
7. **Admission:** all three insert paths (`_insert_ladder_rows`, `LadderService.init_ladder`,
   prestudy) create intro rows; the 3-exercise supply gate no longer rejects words while the drill is
   on (starved words are still sent to generation). `_admit` reads the supply
   **only of the senses it admits**, in one query for any batch size. See the admission section of
   [[features/practice-package.tech]].
8. **Ring-2 restart:** first hooked in `LadderService.record_attempt`. Superseded: Practice attempts
   now move the ladder ([[decisions/ADR-041-practice-moves-the-ladder]]): the `record_exercise_attempt`
   RPC calls `ladder_apply_progress` and Python then calls `intro_drill.restart_if_demoted(db,
   user_id, sense_id, language_id, ladder)` (`services/practice/attempt_recording.py::
   _report_ladder_progress`), setting `result['ladder']['intro_restart'] = True`.
9. **Quota default:** new plans get `max(10, daily_minutes // 6)` new words a day
   (`routes/study_plan.py`); the DB default is 10.
10. **No flag.** The drill is always on (the env switch was removed). Historical note, when off: new words went to ring 1;
    existing intro rows keep being served.
11. **Done 2026-11-10 (second pass):** the review governor counts due drill reviews weighted by
    expected items (`migrations/review_due_words.sql`); the forecast adds 10 drill review
    items per new word (`study_plan_service.reviews_per_new_word_30d`); measurement script
    `scripts/eval_new_word_drill.py` with a baseline at
    [[evaluations/new-word-drill-baseline-2026-11-10]].
12. **Atomic word commit:** `intro_commit_word` (`migrations/intro_commit_word.sql`) locks the
    row, checks it is still at the posted stage, inserts the attempt rows and updates the ladder
    row in one transaction; evidence, ledger and generation follow in Python.
13. **Spacers:** with fewer than 5 drill words, up to 3 of the session's ordinary items go
    between two showings of the same word when fewer than 2 items would separate them
    (`SPACER_MIN_GAP`); they are recorded as normal practice attempts and not served again.
14. **Shared counting:** `countWord` in `intro_drill.js` mirrors the server `recount` (pinned by
    the shared fixture); the prestudy page loads it and uses it to decide which primed words met
    session 1. Prestudy keeps its own staged UI (readiness check, boosters).
15. **Ladder handoff:** the ring-2 restart now fires from Practice attempts — see
    [[decisions/ADR-041-practice-moves-the-ladder]].
16. **Never-taught words met in practice (2026-11-15, [[decisions/ADR-046-untaught-words-start-the-drill]]):**
    `intro_drill.route_untaught(service, user_id, language_id, payload)` runs in `get_session` (every
    mode, tail included) after prestudy follow-ups and before the intro block, and on the review
    half of `get_extra_round`. For each served `sense_id` (skipping prestudy follow-ups, gate /
    stress-test markers; DT error cards were also skipped until 2026-12-18) it calls `untaught_sense_ids`: no `user_word_ladder` row,
    `user_vocabulary_knowledge.word_test_correct = 0` and `p_known < UNTAUGHT_MAX_P_KNOWN` (0.5), or no
    knowledge row. Of those, `drillable_sense_ids` (lemma + gloss, as `build_block` needs) are
    admitted, at most `UNTAUGHT_MAX_PER_SESSION` (5) **and within today's new-word quota** (since
    2026-12-26: `_untaught_room` = effective quota − started today − routed words still waiting for
    session 1, `pending_untaught`; no study plan = the cap only), as intro stage-1 rows due today with
    `intro_history = [{event:'overload', source:'practice', date, at}]` — `bypasses_quota` and the
    governor SQL already treat `overload` as a review served in every mode, so no migration. Their
    items, and those of over-cap never-taught words, are removed from `payload['items']`;
    `block_for_session` (which also takes `pending_untaught` off the brand-new slots) then picks the new rows up from `due_rows`. The payload carries
    `untaught_routed: {admitted, deferred}` when anything moved. An insert failure (e.g. a
    concurrent admission) leaves the payload untouched. Extra rounds subtract routed items from
    `extra.reviews_served` (they are counted again as drill words). Tests:
    `tests/test_intro_drill.py::test_untaught_sense_ids`, `test_route_untaught_*`.
17. **Typed readings (2026-12-26):** `LinguaPrestudy.parsePinyinInput(input, numbered)` cuts the input at the
    reference's syllables, so joined pinyin (`yìnshuāshù`, `yin4shua1shu4`) is read like spaced pinyin; a space or tone
    number inside a syllable is still wrong. `gradeJa` accepts small-vowel loanword romaji (フォ `fo`), `-` for ー,
    a written-out long vowel for ー (こうひい), `shimbun` and `matcha`. Vowel length still counts: `tokyo` is wrong
    for とうきょう. A Japanese word written only in kana is not asked for its reading (`asks_reading`, `hasTypedReading`).

## Architecture Overview

> **Design-time sketch.** Where the diagram below differs from the "Implementation notes (as built)"
> section above, the notes win: there is no `intro_stage`-only column design with new RPCs
> `intro_due_words` / `intro_complete_session` (never built; the live RPC is `intro_commit_word`),
> no `PracticeSessionService._inject_intro_block` (the block is built by
> `intro_drill.block_for_session`, called from `get_session`), and no the planned drill-engine module
> (the engine is `static/js/session/players/intro_drill.js`).

A new per-word state machine, **intro stages 1–4**, sits in front of the ladder and replaces
ring 1 for newly admitted words. Stage state lives on `user_word_ladder`. The practice session
serves due intro words as one `kind: 'intro_drill'` block. The client runs the drill with a
criterion engine extracted from the prestudy prime and posts one result per word per session.
The server advances the stage, writes one knowledge-evidence point per word, and on completing
stage 4 hands the word to the ladder at ring 2.

```
admission (admit_daily_new_words / prestudy)        ── sets intro_stage=1 (or 2), intro_due_date
        │
get_practice_session ── excludes intro_stage IS NOT NULL from ladder pool
        │
get_session ── intro_drill.block_for_session() → due_rows() → services/intro_drill.build_block()
        │                                       (content: lemma, reading, gloss, example sentence,
        │                                        wrong options per word, ladder exercises by group)
client static/js/session/players/intro_drill.js   (criterion counting, spacing, caps)
        │  POST /api/practice/intro/complete
services/intro_drill.complete_word() ── exercise_attempts rows (source='intro')
                                 ── update_from_word_tests_batch (1 row per word)
                                 ── RPC intro_commit_word() → next stage / graduate to R2
```

## Constants (`services/intro_drill.py`, mirrored in `static/js/session/players/intro_drill.js`, test-pinned)

| Name | Value | Meaning |
|---|---|---|
| `INTRO_TARGETS` | `{1: 5, 2: 3, 3: 2, 4: 2}` | counted correct answers to pass a stage |
| `INTRO_COLD_MISS_BUMP` | `1` | added to target for stages 2–4 when the opening cold recall is wrong or "I don't know" |
| `INTRO_ITEM_CAPS` | `{1: 12, 2: 8, 3: 6, 4: 6}` | max items served per word per session; reaching it without the target = stage not passed |
| `INTRO_GAP_DAYS` | `{2: 1, 3: 1, 4: 2}` | days after the *completion* date of the previous stage that the next stage is due (day 0 / 1 / 2 / 4) |
| `INTRO_MIN_GAP_ITEMS` | `4` | intervening items required before a correct answer counts; effective gap = `min(4, block_items_available)` |
| `INTRO_REQUEUE` | wrong: 3–5 places; idk: 2–4 places | as prestudy |
| `INTRO_GRADUATE_FORM_RECOGNITION` | `0.55` | `family_confidence.form_recognition := GREATEST(current, 0.55)` on graduation |
| `INTRO_DEMOTE_TO_STAGE` | `1` | a ring-2 word demoted by `ladder_record_attempt` makes a full intro restart (decided 2026-11-09) |
| `INTRO_STAGE_ITEMS_EST` | `{1: 7, 2: 4, 3: 3, 4: 3}` | expected items per word per stage, for estimates and the overload notice |

## Formats per stage and language

Format keys reuse prestudy stage keys where they exist. A **counted** correct answer needs a
format different from the word's previous counted answer.

| Stage | ja / zh order | en order (no reading) | Fallbacks when an item cannot be built |
|---|---|---|---|
| 1 | `read_typed`, `def_mc`, `read_typed2`, `rev_mc`, `cloze_mc` | `def_mc`, `rev_mc`, `cloze_mc`, `recall_typed`, `ex_use` | missing reading → drop reading stages, add `recall_typed`; missing sentence → `ex_use`, else drop |
| 2 | **cold** `read_typed`, then `ex_use`, `ex_judge`, `def_mc` | **cold** `recall_typed`, then `ex_use`, `ex_judge`, `rev_mc` | no exercises → `rev_mc`, `cloze_mc` |
| 3 | **cold** `read_typed`, then the first group/type in `ex_use`∪`ex_judge` not in `intro_history.formats` | **cold** `recall_typed`, same | `cloze_mc` |
| 4 | **cold** `read_typed`, then a productive item: `cloze_typed` or `ex_use` with typed answer (typed cloze, translation) | **cold** `recall_typed`, same | `recall_typed` (ja/zh: type word from gloss) |

New formats (not in prestudy today):
- `recall_typed`: prompt = learner-language gloss; answer = lemma (ja: kana or kanji form accepted; zh: hanzi or pinyin with tones; en: case-insensitive, trimmed, one-edit typo tolerance for words ≥ 6 letters reported as "almost").
- `cloze_typed`: example sentence with the word blanked; answer typed, graded as `recall_typed`.

**Reading display (2026-11-16):** for Chinese the drill shows the reading as tone-marked pinyin
only, under the word and on the feedback line (`readingText()` in
`static/js/session/players/intro_drill.js`, exported, via `static/js/session/pinyin-format.js`).
Stored pronunciations are often "marked (numbered)" (`bú huì (bu2 hui4)`); the numbered part stays
on `reading.numbered` and is used for grading only, so typed tone-number answers are graded as
before. Japanese readings are unchanged.

**"Type it as" after a missed typed reading (TASK-997, 2026-11-17).** After a wrong or skipped
(`I don't know`) `read_typed` item in Chinese, the feedback shows the tone-marked answer plus a muted
line "Type it as: bian4 de2" (`.intro-fb-type ld-muted`, key `intro.type_it_as` in all four locales).
`typeableReading(word, lang)` builds the candidate from `reading.numbered` (spaces collapsed, `u:`
written `v`) and returns it only if `gradeReading` accepts it; otherwise no line. Never on a correct
answer, another item type or Japanese. Checked over all 3,892 distinct zh (lemma, "marked
(numbered)") pairs in the database: every one gets a hint the checker accepts. Seen on the real app
2026-11-17 (real `/api/practice/session` payload, POSTs answered locally): "印刷术 · yìn shuā shù —
… / Type it as: yin4 shua1 shu4", no document scroll, Next in the dock (50 px). Prestudy uses the
same rule (`typeAs` in `static/js/prestudy/prestudy.js`).

The format sequence is a *preference order*. After a miss the engine re-queues the same item;
after a correct-but-not-counted answer (gap too short) it re-queues the next format.

## Database Impact

### Migration `migrations/new_word_drill.sql` (LIVE-DB, approval-gated)

```sql
ALTER TABLE public.user_word_ladder
  ADD COLUMN IF NOT EXISTS intro_stage     smallint NULL CHECK (intro_stage BETWEEN 1 AND 4),
  ADD COLUMN IF NOT EXISTS intro_due_date  date     NULL,
  ADD COLUMN IF NOT EXISTS intro_history   jsonb    NOT NULL DEFAULT '[]'::jsonb;
CREATE INDEX IF NOT EXISTS idx_user_word_ladder_intro_due
  ON public.user_word_ladder (user_id, intro_due_date) WHERE intro_stage IS NOT NULL;
-- exercise_attempts.source: add 'intro' to exercise_attempts_source_check
-- user_study_plans.new_words_per_day: ALTER ... SET DEFAULT 10;
--   UPDATE ... SET new_words_per_day = 10 WHERE new_words_per_day = 5  (old default; other values kept)
```

- `intro_stage` = the **next** stage to run; NULL = not in intro (legacy row or graduated).
- `intro_history` entries: `{stage, date, target, counted, items, cold_correct, formats:[...], passed}`;
  capped at the last 8 entries.
- While `intro_stage IS NOT NULL`: `word_state = 'new'`, `current_ring = 1`, `review_due_at = NULL`.
- No backfill: legacy ring-1 rows keep `intro_stage = NULL` and the old ring-1 path.

### `exercise_attempts`

Every intro item answer is one row: `source = 'intro'`, `sense_id` set, `exercise_id` NULL for
built formats (`exercise_type = 'intro_' || format`) or the real exercise id for `ex_*` items,
`is_first_attempt = (first time this item was shown in this session)`, `time_taken_ms`. This
makes `ladder_new_word_state.started_at` see intro starts with no change, and keeps the minutes
ledger and `review_item_seconds` honest. These rows do **not** call `ladder_record_attempt` or
per-attempt exercise BKT.

### Changed SQL

- `get_practice_session`: ladder candidate pool adds `AND uwl.intro_stage IS NULL`.
- `ladder_new_word_state`: `servable` becomes `(intro_stage IS NOT NULL AND has_intro_content) OR (>= 3 active exercises)`, where `has_intro_content` = sense has a gloss in the learner's definition language and an example sentence (and a reading for ja/zh). This relaxes the supply gate for admission (see Decision 4).
- `ladder_record_attempt` demotion branch: when demoting from ring 2, set `intro_stage := 1`, `intro_due_date := p_today + 1`, `word_state := 'new'`, `review_due_at := NULL`, reset `family_success_dates.form_recognition := []` and `gates_passed.gate_a := false`, instead of `current_ring := 1`. `intro_history` is kept (append `{event:'restart', date}`).

### New RPCs (SECURITY DEFINER, `service_role` EXECUTE only — ADR-034)

> **Not built as written.** `intro_due_words` and `intro_complete_session` below were the design; neither exists live or in code (live check 2026-11-23). Due words are read in Python (`intro_drill.due_rows`, `due_review_count`) and a finished word is committed by `intro_commit_word(p_user_id, p_sense_id, p_stage, p_attempts, p_update)` (live; see note 12 above). The specs below are kept as the design record.

### `intro_due_words(p_user_id uuid, p_language_id smallint, p_today date, p_limit int DEFAULT 60): jsonb`
- **Purpose:** the intro words due today, ordered stage DESC (finish older words first), then `intro_due_date`, then admission time.
- **Returns:** `[{sense_id, stage, target_base, due_date, history}]`.
- **Errors:** none; empty array when nothing is due.

### `intro_complete_session(p_user_id uuid, p_language_id smallint, p_today date, p_results jsonb): jsonb`
- **Purpose:** apply one finished block atomically.
- **Arguments:** `p_results` = `[{sense_id, stage, target, counted, items, cold_correct, formats, passed}]`; rows whose `stage` ≠ the row's current `intro_stage` are ignored (idempotent replays).
- **Effects per word:** append to `intro_history`; if `passed` and stage < 4 → `intro_stage += 1`, `intro_due_date := p_today + INTRO_GAP_DAYS[next]`; if `passed` and stage = 4 → **graduate**: `intro_stage := NULL`, `current_ring := 2`, `word_state := 'active'`, `family_confidence.form_recognition := GREATEST(…, 0.55)`, `family_success_dates.form_recognition :=` the last two intro session dates, `review_due_at := now()`; if not `passed` → stage unchanged, `intro_due_date := p_today + 1`.
- **Returns:** `{advanced:[…], graduated:[…], repeated:[…]}`.

## API / RPC Surface

### Session payload: `kind: 'intro_drill'` item
Injected by `intro_drill.block_for_session(service, user_id, language_id, mode)` in
`SessionAssemblyMixin.get_session` (`services/practice/session_assembly.py`) (modes `acquisition`, `maintenance`, `auto`; not `tail`), placed first in the queue.
Practice mode (2026-11-06 split): stage 2–4 words are review chunks; stage 1 words are held back
and offered with the "Learn new words" prompt (`static/js/session/tail.js` `splitPracticeQueue`).

```json
{ "kind": "intro_drill", "id": "intro-<date>", "words": [
  { "sense_id": 123, "stage": 2, "target": 3, "cap": 8,
    "lemma": "…", "reading": {"shown": "…", "numbered": "…"} | null, "gloss": "…",
    "sentence": "… ___ …" | null, "formats": ["read_typed", "ex_use", "ex_judge", "def_mc"],
    "example": "…" | null, "teach": false, "cold": true, "options": [{"lemma": "…", "def": "…"}],
    "exercises": {"use": [<exercise>], "judge": [<exercise>]} } ],  // only kinds the word's session can show, no `hant` copy (TASK-1394)
  "spacers": [<up to 3 ordinary practice items, only when words < 3>],
  "est_minutes": 6 }
```
Content is built by `services/intro_drill.build_block(db, user_id, language_id, due)` reusing
`prestudy._load_senses`, `_load_exercises`, `trim_exercise`, `group_exercises`.
Its reads (exercise content, senses, gloss plan, explanations, related words) run side by side;
`due_rows` filters by language inside the same `user_word_ladder` query.

**Wrong options (`services/drill_distractors.py`, 2026-12-26).** `options` holds up to
`OPTIONS_PER_WORD` (5) per word, best first; the player draws 3. `load_related` runs beside the
other block reads: one read of `calibration_distractor_cache` (mode `definition`, all the block's
words at once), then one `_load_senses` for the neighbours. `for_block` then picks, without further
queries: (1) neighbours of the same part of speech, (2) up to `MAX_LOOKALIKES` (2) dictionary words
sharing a character, (3) dictionary words nearest in frequency, (4) neighbours of another part of
speech, (5) the block's other words. (2) and (3) come from the gloss pool in memory
(`definition_serving.get_pool`). A verb glossed "to …" gets only "to …" options from (1)–(3).
`also_right` drops a word when one lemma contains the other, cosine > `MAX_SIMILARITY` (0.72), the
Japanese readings are equal, the glosses share a listed equivalent, one gloss's equivalent occurs
in the other gloss, one study-language definition names the other word, or, when their cosine was
never measured, the glosses share any telling word (例如 "for instance … example" / 比如 "for
example"). A word with no gloss in the learner's language is asked in the study language and its
options are too. With fewer than 2 options the word gets no multiple-choice formats
(`word_formats(has_options=False)`).

**The card (`teach`).** True for stage 1. `next()` returns `{teach: true}` for the word before any
question; `taught(item, ms)` records `shown: {pos, ms}` and sets the word's last position, so the
gap rule spaces the first question from the card. `recount(..., shown_pos)` and `countWord(...,
shownPos)` start from the same position. The reading time (at most `SHOWN_MAX_MS`, 60 s) is added
to the word's study time. `est_minutes` counts the card as one item.

### `POST /api/practice/intro/complete`
- **Body:** `{block_id, results:[{sense_id, stage, target, counted, items, cold_correct, formats, passed}], attempts:[{sense_id, format, exercise_id?, correct, idk, first, ms, given}], active_ms, client_event_id}`. As built: `{results:[{sense_id, stage, n_words, formats, attempts:[{pos, format, correct, idk, ms, exercise_id?, given?}], shown?:{pos, ms}}]}` (docstring in `routes/practice.py`)
- **Validation:** sense_ids must be intro rows of this user with `intro_stage = stage`; `attempts` ≤ 400; `passed` is **recomputed server-side** from `attempts` with the same counting rules (client value ignored).
- **Side effects:** `exercise_attempts` rows (source `intro`); one `update_from_word_tests_batch` row per word with `side_effects=False` (stage 1: majority rule of `prestudy.evidence_rows`; stages 2–4: `cold_correct`); `intro_complete_session`; minutes to `study_time_ledger` (kind `practice`); generation request (reason `intro`) for words with < 3 exercises after stage 1.
- **Returns:** RPC result. **Auth:** `@supabase_jwt_required`.

### Prestudy integration (`routes/tests/prestudy.py` evidence route, `services/prestudy.py`)
After a `prime` is recorded: for each drilled sense, `met = all five stage-1 formats answered correct at least once with prestudy's interleaving` (the client already records per-stage results). Admit via `intro_drill.admit_prestudy(service, user_id, language_id, drilled, met)` (the design called it `admit_prestudy_words`):
- within today's remaining quota (`new_word_state.effective − (unstarted + started_today)`): insert/upsert row with `intro_stage = 2 if met else 1`, `intro_due_date = tomorrow if met else today`, and an `intro_history` entry `{stage:1, source:'prestudy', …}` when met;
- over quota: the evidence response carries `overflow: {fits, over, sense_ids:[…], extra_minutes_per_day}` where `extra_minutes_per_day = over × Σ INTRO_STAGE_ITEMS_EST / 4 × review_item_seconds / 60` (rounded up). Nothing is admitted for the over-quota words until the learner chooses:
  - **Queue for later** (default, also applied if the learner closes the page): nominate at the front of Queue A1 with reason `prestudy`; when admitted on a later day, `intro_stage = 1`.
  - **Add them all now**: `POST /api/tests/<id>/prestudy/admit-overflow` `{session_id, sense_ids}` → admitted exactly as within-quota words (stage 2 if met, else 1). Validated: sense_ids ⊆ the session's overflow list, session ≤ 6 h old, each id at most once. Logged in the prime session's metrics as `overloaded: n`.
- Existing ladder rows (any state) are left alone. `prestudy_followups` rows are not created for senses admitted here (their next-day review *is* intro stage 2).

## Component Specification (UI)

### Drill engine (design: the planned drill-engine module; as built: `static/js/session/players/intro_drill.js`)
- **Exports:** `createDrill({words, distractors, spacers, mode:'intro'|'prime'|'followup', rng})` → `{next(), answer(itemId, {correct, idk, given, ms}), state(), results()}`.
- **State per word:** `{stage, target, cap, served, counted, lastCountedFormat, lastShownAt, coldDone, coldCorrect, formatsUsed[]}`; global `pos` (item counter).
- **Counting rule:** `correct && !idk && pos − lastShownAt − 1 ≥ effGap && format ≠ lastCountedFormat` → `counted++`.
- **Scheduling:** round-robin across words with unmet targets in shuffled order; never the same word twice in a row; insert a spacer when the only remaining word would violate the gap; stop a word at `counted ≥ target` (passed) or `served ≥ cap` (not passed).
- **Cold item:** stages 2–4 always serve the stage's cold format first for each word; on wrong/idk, `target += 1`.
- Prestudy keeps its own stage list and readiness check but calls the same engine for typing grading and requeue, so both paths share one implementation (graders `gradeJa`, `gradeZh`, `gradeReading` move into the module).

### `static/js/session/players/intro_drill.js` (new)
- **Props (ctx):** `item` (the `intro_drill` payload), `languageId`, `onComplete`.
- **Renders:** typed and MC items with prestudy's markup and CSS classes; ladder `ex_*` items via `static/js/exercise-renderers.js`; spacer items via the practice player.
- **Header:** "New words — N to go", per-word pips (counted / target).
- **On finish:** POST `/api/practice/intro/complete`, then `onComplete()`. On POST failure: retry once, then keep results in `sessionStorage` under `intro:<block_id>` and retry on next session load (idempotent server side).
- Registered in `player_registry.js` under `intro_drill`.
- **i18n:** keys `intro.title`, `intro.progress`, `intro.cold_hint`, `intro.recall_typed_prompt`, `intro.cloze_typed_prompt`, `intro.almost`, `intro.done` × en/zh/ja/es.

## Key Architectural Decisions

1. **Criterion counting, not fixed question counts** — see [[decisions/ADR-040-criterion-based-new-word-drill]].
2. **Intro replaces ring 1 for new admissions only.** Rationale: ring 1's formats (phonetic recognition, definition match) are subsumed by the intro formats; keeping both would double-drill. Alternatives rejected: migrating legacy R1 rows (they already have attempt history the intro cannot represent).
3. **One knowledge-evidence point per word per session.** Rationale: 5–17 same-session answers would push BKT `p_known` to "known" in one sitting; the cold recall is the honest retention signal. Alternative rejected: per-item BKT with a lowered learn rate (harder to reason about, still inflates).
4. **Supply gate relaxed for intro.** Rationale: stage 1 needs only gloss + sentence (+ reading); ladder exercises are needed from stage 2 and generation is requested at admission. Under 7% of test-linked senses had 3+ exercises on 2026-10-29, so the old gate would starve the drill. Risk: a word reaches ring 2 with no exercises and stalls — already true today for ring-1 words; logged as a metric.
5. **Server recomputes `passed`.** The client is untrusted (ADR-034); attempts carry enough to recount.

## Security Considerations

- All writes go through the Flask route with the service client; new RPCs are not EXECUTE-able by `authenticated` (ADR-034).
- The route accepts only the caller's own intro rows at their current stage; replays are no-ops.
- `attempts` length-capped; `given` truncated to 500 chars as in prestudy.

## Testing Strategy

- **Engine (vitest):** counting rule (gap, distinct format, idk), cold bump, caps, never-twice-in-a-row, spacer insertion with 1–2 words, en format list without readings, deterministic with a seeded rng.
- **Python:** `intro_drill.build_block` fallbacks (no reading, no sentence, no exercises); server recount of `passed` matches engine fixtures (shared JSON fixtures in `tests/fixtures/intro_drill/`; tests in `tests/test_intro_drill.py`); prestudy admission within/over quota.
- **SQL (the planned new_word_drill_test.sql was never added; no SQL test for the drill exists at commit 0d345e98):** stage advance and due dates 0/1/2/4 from completion date; repeat on fail; graduation fields; idempotent replay; ladder pool excludes intro rows; demotion R2 → stage 3; `ladder_new_word_state` counts an intro-only start.
- **Browser (Playwright, phone size):** one block of 3 words end to end in practice mode; summary card returns.

## Measurement

Compare words admitted after rollout with words admitted in the 60 days before:
- first-try pass rate of Gate A and of the stress test;
- ring-2 demotion rate within 14 days of reaching ring 2;
- cold-recall correctness at stages 2/3/4 (a direct 1-, 1- and 2-day retention curve);
- minutes per word to graduation from intro, and words graduated per week.
Script: `scripts/eval_new_word_drill.py` → `wiki/evaluations/new-word-drill-<date>.md`. Two learners: treat as a sanity check, not a significance test.

## Block length (TASK-1380, 2026-12-23)

A planned `acquisition` block (not a tail round) teaches `max(1, round(minutes / minutes per new word))` brand-new
words (`new_words_for_minutes`, `block_for_session(max_new=…)`). 
**Every block fits its minutes (2026-12-26, [[decisions/ADR-093-day-fits-its-minutes]]).** `fit_rows` counts session 1 at
the minutes per new word and sessions 2-4 at `INTRO_STAGE_ITEMS_EST` × 10 s, and keeps the words that fit (at least one). New words
come first in an `acquisition` block; in other blocks one new word does, and reviews leave a third of the block for
ordinary exercises when there are any. `_fit_items` then keeps the exercises that fit beside the drill. `est_minutes` uses the same
figures. Words rated as known (`prestudy.rated_known`, 0.75) are taken out of session 1 by `block_for_session`, out of the
quota by `_new_word_state`, out of queue A1 by `_nominate_new_words`, and are not routed by `route_untaught`.
