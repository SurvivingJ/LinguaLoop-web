---
title: Translation question check — Technical Specification
type: feature-tech
status: in-progress
prose_page: ./translation-question-check.md
last_updated: 2026-12-23
dependencies:
  - "exercises.tags, exercise content files (ADR-049)"
  - "prompt_templates: translation_uniqueness_judge, tl_nl_translation_generation"
  - "migrations/translation_question_check_prompts.sql (apply before the code is deployed)"
breaking_change_risk: low
---

# Translation question check — Technical Specification

## Architecture Overview
`services/translation_questions.py` finds, checks, repairs and stores. `judges/translation_uniqueness.py` is the model check. Two callers:

- `translation_question_check_nightly` (`web/scheduler.py`, 04:40 UTC): 100 questions or 20 minutes.
- `scripts/check_translation_questions.py`: for a backlog; dry run unless `--apply`.

## Database Impact
- **Reads** active `exercises` of type `tl_nl_translation` whose `tags.translation_check.version` is not `CHECK_VERSION`.
- **Writes** `tags.translation_check = {version, result, faults}`; `result` is `passed`, `repaired` or `unrepaired`.
- **Content** through `store.write_sense(update_contents, expected_version)`, one write per word. A `ContentWriteConflict` leaves the word for the next run.
- Chinese content also holds a Traditional copy (`hant`), which Traditional readers are served. Every content change rebuilds it; its sentence is kept when the Simplified sentence did not change, because some were corrected by hand.
- A write gives every exercise of the word a new `content_version`, so explanation files written for the old version ([[decisions/ADR-064-exercise-explanations-generated-once-and-cached]]) stop being used. None existed for these words on 2026-12-23; check before raising `CHECK_VERSION`.
- Never writes `is_active`. See [[database/schema.tech]].

Raise `CHECK_VERSION` to have every question checked again.

## API / RPC Surface
### `check_translation_question(db, tl_sentence, correct_translation, wrong_options, language_id, nl_language_code): QuestionVerdict`
- **Returns:** `answer_ok`, and per option `rating` (5 = good wrong option, 1 = also correct), `tense_only` (same statement at another time) and `natural`. An option is kept only when it is rated 5, not `tense_only`, and `natural`.
- **Errors:** `JudgeUnavailable` (no reply), `UnreadableVerdict` (a verdict is missing). Neither is a pass.

### `check_question(db, content, language_id): Result`
- Structural faults first (no model call), then the check, then up to two rewrites, each checked. Keeps the best three wrong options, at least two.

### `run(db, limit, seconds, language_id, retry_unrepaired, apply, workers, on_result): dict`
- **Returns:** counts: `found`, `passed`, `repaired`, `unrepaired`, `unreadable`, `changed_meanwhile`, `storage_failed`, `content_unavailable`, `model_unavailable`, `fault_*`.

## Key Architectural Decisions
1. **Decision:** repair questions, never hide them. **Rationale:** owner's instruction, 2026-12-23. **Alternatives rejected:** switching off all 843.
2. **Decision:** a nightly sweep, not a check at the point of writing. **Rationale:** no code writes these questions today, and a sweep covers any source.
3. **Decision:** no fail-open path. **Rationale:** the old check kept every option when the model was down, which looks like a pass.

4. **Decision:** keep only options rated 5, and ask about tense separately (check version 2). **Rationale:** the first live run kept options rated 4, and 36 of the 58 questions it passed failed the stricter rule; read by hand, many differed only in tense. **Cost:** some fair options are rewritten too.

## Security Considerations
No learner input and no learner data reach the prompts.

## Testing Strategy
`tests/test_translation_questions.py`, `tests/test_translation_uniqueness_judge.py`.

Measured 2026-12-23 with Claude Sonnet, nothing stored: 41 hand-labelled wrong options, judged twice, 82 of 82 as labelled;
the right answer judged as labelled in 27 of 28. On 30 random live questions (24 zh, 6 en) 5 passed and 25 were repaired in 23 s with 8 workers.
**Not measured:** the models named in the prompt rows (`qwen/qwen3.7-plus`, `google/gemini-3.5-flash-lite`), which the nightly job uses.
