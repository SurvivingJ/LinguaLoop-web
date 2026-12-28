---
title: Level Test — Technical Specification
type: feature-tech
status: in-progress
prose_page: ./level-test.md
last_updated: 2026-12-28
dependencies:
  - "migrations/calibration_level_test.sql"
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

**Live state (2026-12-28).** The code is merged (PR #157). `migrations/calibration_level_test.sql` is applied:
function body hashes equal the file's, service role only, constraint validated. A rolled-back trial on live data
asked and graded 10 questions. The deployed page has not been checked.

## Database Impact
- `calibration_sessions.mode` gains `'level'`: one row per `(user, word language, definition language)`
  (`uq_calibration_sessions_level`), never ended, `bkt_applied_at` set at creation. `result` holds
  `{"since", "m": [vocab_id], "r": [vocab_id]}`, the questions that could not be built (retried after 30 days).
- `calibration_responses`: `item_kind` meaning or reading; `instrument` NULL on meaning rows, which keeps them
  out of `knowledge_calibration_inputs`.
- `calibration_placement_candidates` is redefined so that level answers do not count towards the placement's
  180-day exclusion.
- Evidence: `update_vocabulary_from_word_tests_batch`, per completed word (see the feature page).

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
| `calibration_level_summary(user, L, D, vocab_ids, level_idx)` | counts per level; a word in two levels counts in the lower |
| `calibration_level_missed(user, L, D, vocab_ids, limit, offset)` | words whose latest answer was wrong, commonest first |
| `calibration_level_ledger(user, L, since)` | latest outcome per word for practice admission: `{a2, a2r, ok}` |

Live timings on 5,562 words with no answers yet (2026-12-28): a question 0.42 s warm (2.9 s on a cold first call),
an answer under 0.8 s, the counts 0.4 s. PostgREST's statement timeout is 8 s.

## Estimate
Per question kind, with `n` asked of `N` askable, `r` right, `w` wrong picks: score per word 1, 0 (don't know)
or −1/3 (wrong pick); `p` = mean score clamped to [0, 1]. `known = p·N`; `margin = 1.96·N·sqrt(var/(n−1)·(1−n/N))`,
0 when `n = N`, no figure when `n < min(20, N)`. Words are drawn in random order, which is what makes the
answered part a sample of the level.

## Vocabulary estimate (ADR-096, TASK-1401)
`knowledge_level_census(user, L, D, instrument)` (`migrations/knowledge_level_census.sql`; **not applied yet**)
returns, per frequency band, the level-tested words of the pool and the estimate's sample answers on those same
words. `knowledge_report.summary` and the nightly snapshot pass it to `ke.estimate_range(measured=...)`. A
failed call makes the summary unavailable (503) rather than showing a different number, so the migration must be
applied before the code is deployed.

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
