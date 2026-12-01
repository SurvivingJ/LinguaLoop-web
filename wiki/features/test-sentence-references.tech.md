---
title: Test Sentence References — Technical Specification
type: feature-tech
status: in-progress
prose_page: ./test-sentence-references.md
last_updated: 2026-11-23
dependencies:
  - "tests.transcript, tests.vocab_token_map"
  - "services/dual_translation/passage_builder.segment_sentences"
  - "dt_passage, dt_passage_reference, dt_submission (unchanged grading path)"
  - "scripts/fat_seed_runner.py (pattern), scripts/upload_exercises.py (upload pattern)"
  - "Claude subagents via .claude/skills (authoring, review)"
open_questions:
  - "OPEN: apply migrations/test_sentence_references_l1_script_escapes.sql (written, NOT applied live as of 2026-11-23). The live L1-script trigger has a wrong Han range and would reject Hangul or Yi L1 text; see 'Known limitations'."
  - "OPEN: make scripts/upload_sentence_references.py transactional (insert, deactivate and activate are three separate calls)."
breaking_change_risk: low
---

# Test Sentence References — Technical Specification

## Architecture Overview

```
tests.transcript ──(TASK-900 cleanup)──► tests.transcript (clean, hash)
        │
        ▼ segment_sentences (CJK-aware, existing)
test_sentences (test_id, idx, char span, token span, l2_text, transcript_hash)
        │
        ▼ scripts/sentence_ref_runner.py export → briefs
author subagents (skill: sentence-reference-authoring)  ──► RUN/sentence_refs/docs/<test_id>.<l1>.json
        │  check (deterministic)
        ▼ review-pack
reviewer subagents (skill: sentence-reference-review, fresh context) ──► RUN/sentence_refs/reviewed/… + verdicts
        │  assemble
        ▼ scripts/upload_sentence_references.py (service role, dry run first)
test_sentence_references (sentence_id, l1_language_id, l1_text, provenance, verdict, tightness, is_active)
        │
        ▼ at session time (routes/dual_translation.py)
dt_passage(sentence_start, sentence_end) ← assembled from sentences; reference = join(active refs)
        │
        ▼ existing cascade (OpenRouter, dual_translation_tier1..3) — unchanged
dt_submission / dt_grade / dt_error_instance (+ per-primed-word rows, TASK-910)
```

## Database Impact

### New: `test_sentences`

| column | type | notes |
|---|---|---|
| `id` | bigint PK | |
| `test_id` | uuid NOT NULL | FK → tests ON DELETE CASCADE |
| `idx` | smallint NOT NULL | 0-based sentence index; UNIQUE (test_id, idx) |
| `char_start`, `char_end` | integer NOT NULL | half-open span in `tests.transcript` |
| `token_start`, `token_end` | integer NOT NULL | half-open span in `tests.vocab_token_map`; NULL when the test has no token map |
| `l2_text` | text NOT NULL | the sentence, terminator attached, equal to `substr(transcript, char_start, …)` (CHECK via trigger) |
| `transcript_hash` | text NOT NULL | sha256 of the transcript at segmentation time |
| `created_at` | timestamptz | |

Indexes: `(test_id, idx)`. RLS on (ADR-034); read via Flask only.

### New: `test_sentence_references`

| column | type | notes |
|---|---|---|
| `id` | bigint PK | |
| `sentence_id` | bigint NOT NULL | FK → test_sentences ON DELETE CASCADE |
| `l1_language_id` | smallint NOT NULL | FK → dim_languages |
| `l1_text` | text NOT NULL | the reference; CHECK: no script of the test's L2 (trigger using `dim_languages`) |
| `author_model` | text NOT NULL | e.g. `claude-sonnet-5-5` (the subagent's model) |
| `prompt_version` | text NOT NULL | skill version string |
| `arm` | text | `sentencewise` \| `aligned` (pilot) or NULL |
| `reviewer_model` | text | |
| `review_verdict` | text NOT NULL DEFAULT 'pending' | CHECK: `pending` \| `pass` \| `rewritten` \| `fail` |
| `tightness` | real | Tier 0 similarity of the reviewer's blind back-translation to `l2_text`, 0–1 |
| `entailment_ok` | boolean | reviewer's mutual-entailment judgement |
| `is_active` | boolean NOT NULL DEFAULT false | at most one active per (sentence_id, l1_language_id): partial unique index |
| `run_id` | text | RUN directory name (provenance) |
| `created_at` | timestamptz | |

### Changed: `dt_passage`

Add `sentence_start smallint NULL`, `sentence_end smallint NULL` (inclusive index range in
`test_sentences` for `source_ref_id`), and a partial unique index on
`(source_ref_id, sentence_start, sentence_end)` where both are not null, so a range is created
once and reused. Existing rows keep NULLs.

### Changed: `tests`

Add `transcript_hash text` maintained by the cleanup script; no trigger (transcripts are edited
only by admin tooling).

Migration file: `migrations/test_sentence_references_schema.sql` (TASK-901; **applied live**: `test_sentences` and `test_sentence_references` exist with their L2-span and L1-script trigger functions, verified 2026-11-23). Columns added later and live: `entailment_ok`, `is_active` (NOT NULL, default false), `run_id`, `created_at`, and `faithful_reviews` (smallint NOT NULL default 0, `migrations/test_sentence_references_faithful_reviews.sql`). Backfill: `scripts/build_test_sentences.py` (TASK-902).

## Known limitations (live 2026-11-23)

- **L1-script trigger range.** `test_sentence_references_check_l1_script` (live md5 `fd8764ea…`) builds its Han pattern with a range that starts at U+8C48 instead of U+F900 (the CJK compatibility block). For the language pairs in use (zh, ja and en tests; English or Chinese references) it has no effect. It would wrongly reject Hangul or Yi L1 text, which lie in the wrongly included span. A corrected function is written and pending: `migrations/test_sentence_references_l1_script_escapes.sql` (every range written as a regex escape; expected md5 afterwards `878716b9…`). Not applied.
- **Upload is not transactional** (see the Upload section).

## Generation harness

### Runner — `scripts/sentence_ref_runner.py` (TASK-903)

Mirrors `fat_seed_runner.py`. Commands, all file-based, none calling a hosted model:

| cmd | does |
|---|---|
| `export --language ja --l1 en --limit 30 --arm aligned --out-dir data/sentence_refs/ja/run_NN` | writes `worklist.csv` (test_id, title, n_sentences, sentences as JSON) from `test_sentences` via the admin client, skipping tests with an active reference for that L1 |
| `brief RUN [--width 6]` | writes `<run>/sentence_refs/briefs/author_<NN>.md` (6 tests each) + `rules_authoring.md` |
| `check RUN [--source docs|reviewed]` | deterministic validation (below); writes `check.json` |
| `review-pack RUN` | writes `<run>/sentence_refs/review_packs/review_<NN>.md` listing docs + `rules_review.md`; strips author notes |
| `assemble RUN` | merges reviewed docs + verdicts into `<run>/sentence_refs/upload.json` |
| `status RUN` | per test × L1: authored / checked / reviewed / assembled / uploaded |

### Document shape — `<run>/sentence_refs/docs/<test_id>.<l1>.json`

```json
{"test_id": "6eb4ff60-…", "l2": "ja", "l1": "en", "arm": "aligned", "prompt_version": "sr-1.0",
 "sentences": [
   {"idx": 0, "l2": "趣味で手作りした…有効です。", "l1": "If you want to turn the accessories you make as a hobby into income, building an online business is effective."},
   {"idx": 1, "l2": "まずは…", "l1": "First, start selling on the internet."}
 ],
 "author_notes": "optional, stripped before review"}
```

### Deterministic checks (`services/dual_translation/sentence_refs.py`, TASK-903)

- sentence count equals `test_sentences` count and indices are 0..n-1 in order;
- `l1_text` contains no code points of the L2 script (Han for zh, Han/kana for ja, Latin letters
  beyond proper nouns are allowed for en-L2 only); the check lists the offending characters;
- every Arabic numeral and every proper noun detected in `l2` (token-map senses with
  `part_of_speech` in the proper-noun set, plus katakana loanwords for ja) has a counterpart in
  `l1` (loanword transliteration via a small table or a reviewer flag). Numbers are compared
  **by value** (`missing_numbers`, 2026-11-17; it used to test whether the digit string occurred
  anywhere in `l1`, which failed "1,020,000" for 102万 and let "15" carry a 5): digits with
  thousands separators and decimals, CJK compounds with 百/千/万/亿/兆 (102万 = 1,020,000;
  1亿2000万 = 120,000,000; the bare number is also accepted for a one-part amount), English
  hundred/thousand/million/billion/trillion, N月 ↔ English month name, N0年代 ↔ 19N0/20N0,
  N世纪 ↔ any year in that century. A full-width comma stays a list separator. In the
  reference (never the gold), numbers written as words count too (developer, 2026-11-17):
  English cardinals/ordinals/twice/dozen/half, runs like "one hundred and five", "three
  million", "one and a half", and CJK numerals (三, 十二, 两百, 三百万, 二〇二六). The value
  must still match ("four" does not carry 5). Re-run over every live reference (3,880)
  and every authored/reviewed document on disk (9,936): no new failure;
- no preamble patterns (`この文章は`, `本文`, `This passage`, `---`) in either side;
- length ratio `len(l1)/len(l2)` within per-pair bounds (fitted on the pilot; initial 1.5–6 for
  ja→en, 1.2–5 for zh→en);
- no sentence identical to another sentence's reference in the same doc.

### Review (skill `sentence-reference-review`, TASK-905)

Fresh context. For each document: (1) **blind back-translation** — the reviewer sees only the
L1 sentences and writes an L2 version of each; the runner computes Tier 0 character similarity
against `l2_text` (`services/dictation/grader` normalisation, same as DT Tier 0) → `tightness`;
(2) then the reviewer sees the gold and judges mutual entailment per sentence, flags additions,
omissions, register drift and any L2 leakage, and rewrites failed sentences; (3) writes
`<run>/sentence_refs/reviewed/<test_id>.<l1>.json` and a verdict record
`{sentence_idx, verdict, tightness, entailment_ok, changed}`. Items the deterministic checks
flagged, plus a stratified 15% sample, go to an Opus reviewer; the rest to Sonnet.

### Upload — `scripts/upload_sentence_references.py` (TASK-906)

Reads `upload.json`, resolves `sentence_id` by (test_id, idx) and verifies `transcript_hash`,
inserts `test_sentence_references` rows with provenance, deactivates any previous active row for
the same (sentence, L1) only when the new verdict is `pass` or `rewritten`, one test at a time.
Writes only with `--apply`; `--dry-run` prints the plan; service role only. Idempotent on `(run_id, sentence_id, l1_language_id)`.

**Known limitation (verified in the code 2026-11-23): not transactional.** For each test the script makes three separate database calls: insert the new rows (inactive), deactivate the previous active rows, then activate the new rows. A failure between the calls leaves the sentence without an active reference until the same upload is re-run (the insert is idempotent on `run_id`, so a re-run completes it). There is no wrapping transaction; it would need an RPC.

### Pilot (TASK-907)

30 tests per language (ja, zh, en), L1 = en for ja/zh and zh for en, two arms:
`sentencewise` (author sees the passage, translates one sentence per turn of the document) and
`aligned` (author translates the passage and splits into the aligned array). Same reviewer skill,
blind to the arm. Report: tightness distribution, entailment pass rate, rewrite rate, leakage rate
per arm and language, in `wiki/evaluations/sentence-refs-pilot-<date>.md`. Decision rule:
the arm with higher median tightness wins unless its entailment pass rate is more than 3 points
lower. Sets the tightness floor from the distribution.

### Second review of below-floor references — `scripts/sentence_ref_recheck.py` (TASK-908)

`export --out-dir RUN` reads every active `pass`/`rewritten` reference whose tightness is below
the Produce floor for its test language (`services.prestudy.PRODUCE_TIGHTNESS_FLOOR`: zh 0.70,
en 0.60, ja 0.65) and writes packs of 25: a blind file (the L1 target sentence with its L1
neighbours) and a gold file (the L2 sentence, its L2 neighbours, the current reference). An Opus
reviewer in a fresh context back-translates every target blind (`back/<NN>.json`), then judges
against the gold and rewrites loose references (`verdicts/<NN>.json`; `fail` only for a broken
gold). `score RUN` reruns the deterministic checks on each final reference, computes tightness
from the new back-translation and writes `upload.json` for the normal upload script, which
replaces only the rechecked sentences. A `fail` row is stored inactive, so the previous reference
stays served. `export` skips sentences that already have a row from a `recheck-*` run unless
`--include-rechecked`. Assemble/upload provenance: `author_model`, `arm` and `prompt_version` are taken
from the authored document in `docs/` when the reviewed copy lacks them (reviewers never open
`docs/`).

## API / RPC Surface

### `GET /api/tests/<slug>/sentences?l1=<code>`
- **Purpose:** sentences with the learner's L1 references for the preview and the Produce window
  chooser.
- **Returns:** `{sentences:[{idx, l2_text, char_start, char_end, token_start, token_end, reference:{l1_text, tightness} | null}]}`;
  `l2_text` is omitted when `?mode=produce` and the test's attempt for today is not yet
  submitted (same withholding rule as `?mode=dictation`).
- **Auth:** JWT. **Errors:** 404 unknown test; 409 if sentence hash ≠ transcript hash (stale).

### `POST /api/dual-translation/passage-from-sentences` — removed 2026-11-23 (TASK-1221)
The HTTP route had no caller and was removed; its core is `routes.dual_translation.open_range_passage`, which the prestudy Produce route calls (`POST /api/tests/<id>/prestudy/produce`). The contract below still describes `open_range_passage`.
- **Body:** `{test_id, sentence_start, sentence_end, l1_language_id, primed_sense_ids[]}`
- **Purpose:** find or create the `dt_passage` for the range, verify every sentence has an
  active `pass`/`rewritten` reference for that L1, store `primed_sense_ids` on the session.
- **Returns:** `{passage_id, l1_text, n_sentences}`; never `l2_text`.
- **Errors:** 422 if a sentence lacks a reference (the client falls back to the best fully
  covered window); 403 if the test is not attempted (DT's existing rule).
- **Side effects:** `dt_passage` insert (range columns set), nothing else.

### Changed: window selection (`services/dual_translation/passage_builder.py`)
`select_window_for_primed(test_id, primed_sense_ids, l1_language_id, min=2, max=4)`: score each
range by primed senses covered ×10 + wrong-question senses ×3 − chars/100, require full reference
coverage and mean tightness ≥ floor, return the best. Pure function over `test_sentences` rows;
unit-tested against the demo's five tests.

### Floor override: two agreeing reviews (ADR-050, TASK-1033, 2026-11-17)

`test_sentence_references.faithful_reviews smallint NOT NULL DEFAULT 0 CHECK (>= 0)`
(`migrations/test_sentence_references_faithful_reviews.sql`, applied live 2026-11-17 with a
backfill): the number of distinct `run_id`s whose row for the same (sentence, L1) has the exact
same `l1_text` and verdict `pass`/`rewritten`. `scripts/upload_sentence_references.py` sets it
on insert (`sentence_refs.faithful_reviews(new_row, run_id, prior_rows)`; 0 for `fail`).

Gate, used by `select_window_for_primed` (GET /next and Produce):
`passage_builder.window_meets_floor(idxs, tightness, floor, agreed)`: mean tightness of the
window ≥ floor, leaving out sentences in `agreed` (`faithful_reviews >= 2`,
`sentence_refs.FLOOR_OVERRIDE_REVIEWS`) and sentences with no score; nothing left to average →
passes if every sentence is agreed, else only a floor of 0. `/next` reads `faithful_reviews` in
`dt_next_inputs` (`ag` per test) and its per-table fallback; `services/prestudy.py` (Produce) reads it
with the references; `build_daily_session` mirrors the rule for its adjacent-pair availability count
(`migrations/archive/build_daily_session_dt_agreed.sql`, applied live 2026-11-17).

Live after the decision: agreed rows ja 43, zh 391, en→zh 239; at floor or agreed ja 386/388,
zh 2,985/3,008, en→zh 473/484; fixed 2–4 sentence packing gives zh 856 and ja 83 eligible windows (a lower bound on what `/next` can cut).

### `GET /api/dual-translation/next` serves sentence windows

Since 2026-11-17 `/next` serves only 2–4 sentence windows built from these references (resume,
attempted tests, then untaken tests, skip and reserve); the selection is specified in
[[features/dual-translation.tech]] (`_choose_next`, `dt_next_inputs`). Its window gate is
`select_window_for_primed` with the ADR-050 `agreed` set: `dt_next_inputs` returns `ag` per test,
the per-table fallback reads `faithful_reviews`. The daily session's availability count
(`migrations/archive/build_daily_session_dt_agreed.sql`) applies the same override to adjacent pairs.

### Changed: grader target words (TASK-910)
`grade(submission, target_sense_ids)`: after the cascade, for each target sense locate its
surface in the gold (token map) and in the reproduction (exact surface, else lemma, else
`dt_error_instance` span overlap) → `produced` / `variant` / `omitted`; write one
`user_vocabulary_knowledge` evidence row per sense with the exercise-evidence parameters for the
`contextual_use` family and `exercise_attempts.source = 'prestudy_produce'`.

## Key Architectural Decisions

1. **Sentence grain, assembled windows** — see [[decisions/ADR-037-sentence-level-l1-references]].
2. **Claude agents + skills for bulk content; OpenRouter only for live grading** — developer
   decision 2026-10-30; keeps bulk work off the shared credit account and inside the reviewed
   authoring pattern that word assets use.
3. **Tightness as the quality number** — a reference is good for dual translation when a
   competent back-translation lands near the gold; entailment alone accepts loose paraphrase.
4. **Reviewer blind first, then with gold** — the back-translation must precede seeing the L2,
   or tightness is contaminated (same trap as the unknown-share snapshot).

## Security Considerations

Service-role writes only (ADR-034); RLS on both new tables; no client write path. The sentences
endpoint withholds `l2_text` in produce mode exactly as dictation withholds the transcript.
Reviewer and author documents are repository files, never executed.

## Testing Strategy

- Unit: segmentation spans reproduce the transcript byte-for-byte for every active test (fixture
  from the five demo tests plus one preamble case); deterministic checks reject each failure
  class with a named reason; window selector picks the expected range on the demo fixtures;
  tightness computation equals the dictation grader's normalisation.
- Integration: `export → brief → check → review-pack → assemble → upload --dry-run` on an
  8-test slice with hand-written docs; `open_range_passage` (formerly `passage-from-sentences`) creates once and reuses.
- Pilot report as the acceptance gate for the full run.

## Related Pages

- [[features/test-sentence-references]] — prose
- [[decisions/ADR-037-sentence-level-l1-references]]
- [[tasklist/test-sentence-references.tasks]]
- [[features/dual-translation.tech]] — `dt_*` schema, cascade
- [[features/test-prestudy]] — the workflow
- [[features/csv-exercise-authoring.tech]] — the staged authoring pattern
