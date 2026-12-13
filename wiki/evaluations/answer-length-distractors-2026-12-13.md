---
title: "Questions whose right answer is clearly the longest choice: live count and rewrite trial"
type: evaluation
status: in-progress
last_updated: 2026-12-13
open_questions:
  - "OPEN: Owner decision 2026-12-13: wait before rewriting any live question. When should the judged preview (TASK-1329) and the first batch of 50 (TASK-1330) run?"
  - "OPEN: The OpenRouter key in the cloud session cannot afford the judge's calls (each asks for up to 65,536 tokens; about 40,000 were affordable). Raise the key's limit, or run the script where the production key is set? TASK-1332 would also cap the judge's own request."
  - "OPEN: 43 flagged questions have 78 learner attempts whose selected_answer keeps the old wrong-choice text. Accept that history showing the old text, or leave those 43 questions out of the rewrite?"
---

# Questions whose right answer is clearly the longest choice

Code review item 15 (2026-12-11). Script: `scripts/regenerate_long_answer_distractors.py` (PR #76). **Nothing has been written to the live database.** Task file: [[tasklist/answer-length-distractors.tasks]].

## The rule
The validator's own rule, `question_validator.answer_length_error`: the right answer is longer than every wrong choice by more than 20% **and** by at least 2 characters, counting letters, digits and CJK characters only (spaces and punctuation ignored). The question generator's prompt already asks for equal-length choices (`CHOICE_LENGTH_DIRECTIVE`), but older questions predate the check.

## Live count (read-only, 2026-12-13, questions of active tests)

| Language | Questions | Flagged |
|---|---|---|
| zh (1) | 2,111 | 355 |
| en (2) | 581 | 127 |
| ja (3) | 1,383 | 213 |
| **Total** | **4,075** | **695** |

The same 695 came from a SQL query and from the Python rule. None of the 695 has an `audio_url` or `distractor_types`; every question has four choices and its answer matches exactly one of them. 43 of the 695 have learner attempts (78 rows in `question_attempt_results`); those rows keep the old wrong-choice text the learner picked.

## What the script does
Dry run by default (count and samples). `--preview N` makes LLM calls for N questions per language and prints old and new choices, no write. `--apply --limit N` rewrites **only the three wrong choices** (question, answer, its slot and the explanation never change). A new set is kept only if: three distinct choices, none equal to the answer; the answer is no longer clearly longest; no new choice is more than 1.3x the answer's length; and the distractor-plausibility judge, run fail-closed, rejects none. Each row is re-read before its update and skipped if it changed; every write is recorded (old and new choices) in a JSONL file that `--restore` reverses. `--apply` refuses `--no-judge`.

## Preview result (6 questions, 2 per language, judge off)
All six got sets that pass the length checks. Two of the six had a doubtful wrong choice:
- zh, "行文方式" (answer 56 characters): one new wrong choice is close to a paraphrase of the right answer, so a learner could argue it is also correct.
- ja, 「おいかけます」: the new choices are story events, not meanings of the word, so they no longer answer the question that was asked.
- ja, cold soup: `ひとりでもとに戻ります` is borderline ("goes back to how it was" could be hot or cold).

So the judge has to run on every write. It could not run in the cloud session (key limit), so no judged result exists yet.

## Not done, by owner decision (2026-12-13: "wait for now")
Rewriting the live questions. Next steps, all `[?]` in [[tasklist/answer-length-distractors.tasks]]: a judged `--preview 10` per language, a first `--apply --limit 50` reviewed by hand, then the rest in batches.

## Related Pages
- [[evaluations/codebase-review-2026-11-22]]
- [[tasklist/answer-length-distractors.tasks]]
