---
title: Level Test — Technical Specification
type: feature-tech
status: in-progress
prose_page: ./level-test.md
last_updated: 2026-12-30
dependencies:
  - "migrations/calibration_level_test.sql"
  - "migrations/calibration_level_evidence.sql"
  - "migrations/calibration_placement_rpcs.sql (item builders)"
  - "Storage word lists (services/vocabulary/word_lists.py)"
breaking_change_risk: low
---

# Level Test — Technical Specification

## Architecture Overview
`/level-test` (`templates/level_test.html`, `static/js/pages/level-test.js`) →
`routes/calibration.py` (`/api/calibration/level/*`) → `services/calibration_level.py` →
`calibration_level_*` SQL. Python reads the word list and passes the level's vocab ids; SQL draws, builds,
grades and counts. Items are built by the placement's builders (ADR-057, ADR-060), so a question looks and is
graded like a placement question.

`migrations/calibration_level_test.sql` is live (checked 2026-12-30). **Not applied (2026-12-30):**
`migrations/calibration_level_evidence.sql` and its backfill (TASK-1401). No app code depends on them, so
they can go in before or after the deploy.

## Database Impact
- `calibration_sessions.mode` gains `'level'`: one row per `(user, word language, definition language)`
  (`uq_calibration_sessions_level`), never ended, `bkt_applied_at` set at creation. `result` holds
  `{"since", "m": [vocab_id], "r": [vocab_id]}`, the questions that could not be built (retried after 30 days).
- `calibration_responses`: `item_kind` meaning or reading; `instrument` NULL on meaning rows, which keeps them
  out of `knowledge_calibration_inputs`.
- `calibration_placement_candidates` is redefined so that level answers do not count towards the placement's
  180-day exclusion.
- Evidence, per completed word: `calibration_level_write_evidence` on `user_vocabulary_knowledge`, below. Before
  it is applied: `update_vocabulary_from_word_tests_batch` for right and wrong words, nothing for half-right ones.

| Outcome of the word | `p_known` | Counters |
|---|---|---|
| right: meaning right, reading right or not asked | the word-test update, at least 0.75 | `word_test_correct` + 1; `word_test_wrong` less the level misses written since the word was last right |
| wrong: meaning wrong or "I don't know" | the word-test update, never higher than before | `word_test_wrong` + 1 |
| half right: meaning right and reading wrong, or a reading only, right | new row only: the frequency prior held to 0.20-0.45 (`encountered`) | none (`evidence_count` 0) |
| a reading only, wrong | no write | none |

  A half-right word that has a row on any definition of its first meaning is left alone, because the report
  rates a word by its newest row. `encountered` rows with no evidence are not nominated by queue A1, and a
  `p_known` under 0.5 leaves the word open to the new-word drill. 0.75 is the line in `knowledge_list_buckets`,
  `knowledge_report_words`, `knowledge_report_summary` and `services/prestudy.py`; one wrong word test takes it to 0.21.

## API / RPC Surface
All routes need a JWT. Errors: 400 bad request or a question no longer open, 404 no list / unknown session /
no meanings for the language, 503 word lists unreadable.

| Route | Body or query | Returns |
|---|---|---|
| `GET /api/calibration/level/overview` | `word_language_id`, `definition_language_id?` | `list`, `definition_language_id`, `levels[]` |
| `POST /api/calibration/level/next` | `word_language_id`, `definition_language_id?`, `level`, `scope` (`new`/`missed`), `since?` | `session_id`, `since`, `item`, `exhausted`, `retry` |
| `POST /api/calibration/level/answer` | `session_id`, `response_id`, `position` 0-3 or null, `latency_ms?` | `is_correct`, `kind`, `next_item` (the reading), `reveal` |
| `GET /api/calibration/level/missed` | `word_language_id`, `level`, `offset`, `limit` ≤ 50 | `total`, `rows[{word, reading, gloss, meaning_missed, reading_missed}]` |

A level row: `code, total, not_in_dictionary, words, tested, left, missed, not_askable, both_right`, and
`meaning` / `reading` = `{can, asked, right, idk, wrong, known, margin}` (`reading` also `tone_only`; null when
the level has no reading question). Rate limits: next and answer 120/min; overview and missed 30/min, 600/h.
`/api/calibration/next|answer|end` answer 404 for a level session.

| Function | Does |
|---|---|
| `calibration_level_words(user, L, D, vocab_ids, before)` | per word: askable, latest answers. One `UNION ALL` + `GROUP BY`; joins on these CTEs took 3.8 s on a 5,562-word level |
| `calibration_level_next(user, session, vocab_ids, since)` | resends a pending item of the level, else draws one (half-answered first, then random). `since` = second round |
| `calibration_level_answer(user, session, response, position, latency)` | grades; after a meaning serves the reading; on completion returns the reveal and writes evidence |
| `calibration_level_write_evidence(root response)` | what a finished word writes (table above); returns `right`, `wrong`, `partial` or `none` |
| `calibration_level_summary(user, L, D, vocab_ids, level_idx)` | counts per level; a word in two levels counts in the lower |
| `calibration_level_missed(user, L, D, vocab_ids, limit, offset)` | words whose latest answer was wrong, commonest first |
| `calibration_level_ledger(user, L, since)` | latest outcome per word for practice admission: `{a2, a2r, ok}` |

Local timings on a synthetic 5,562-word level: a question 0.11 s, a second-round question 0.2 s, the counts of
11,000 words 0.2 s. PostgREST's statement timeout is 8 s.

## Estimate
Per question kind, with `n` asked of `N` askable, `r` right, `w` wrong picks: score per word 1, 0 (don't know)
or −1/3 (wrong pick); `p` = mean score clamped to [0, 1]. `known = p·N`; `margin = 1.96·N·sqrt(var/(n−1)·(1−n/N))`,
0 when `n = N`, no figure when `n < min(20, N)`. Words are drawn in random order, which is what makes the
answered part a sample of the level.

My vocabulary's "Your path" card shows the meanings' range of each level that has one (`level-test` overview route,
requested once by `static/js/pages/knowledge.js` when the language has an exam list).

## Words tested before the change
`migrations/calibration_level_evidence_backfill.sql` gives them the new rating from their latest finished
answer; `..._backfill_dry_run.sql` counts them (read only), `..._backfill_rollback.sql` undoes it from
`backup.level_evidence_20261230`, keeping words answered again since.

## Practice admission
`new_word_admission._level_ledger` reads `calibration_level_ledger` beside the other queue reads;
`_with_level_test` merges it into the placement ledger (the later answer decides a word): meaning missed → A2,
reading missed → A2r. Level evidence is ordinary direct-check evidence, so nothing is subtracted from A1.

## Key Architectural Decisions
See [[decisions/ADR-095-level-test-asks-every-word]].

## Security Considerations
Keys never leave the server. Every function is service-role only; the session is checked against the user in
each. Vocab ids come from the server's word list, not the client.

## Testing Strategy
- `tests/test_calibration_level_sql.py`: the SQL on a throwaway Postgres (`tests/sql/fixtures/calibration_level_base.sql`).
- `tests/test_level_test.py`: the estimate, the service and the routes.
- `tests/test_placement_admission.py`: the merge with the placement ledger.

Related: [[database/schema.tech]] · [[api/rpcs.tech]] · [[features/calibration.tech]]
