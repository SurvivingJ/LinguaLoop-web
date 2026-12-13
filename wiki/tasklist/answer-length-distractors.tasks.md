---
title: "Answer-length distractor rewrite — Task Breakdown"
feature: answer-length-distractors
prose_page: ../evaluations/answer-length-distractors-2026-12-13.md
tech_page: ../evaluations/answer-length-distractors-2026-12-13.md
total_tasks: 4
done: 0
last_updated: 2026-12-13
---

# Answer-length distractor rewrite — Task Breakdown

Owner decision 2026-12-13: **wait for now** before rewriting any live question; filed here. The script is merged-ready in PR #76 and writes nothing unless run with `--apply --limit N`. Record: [[evaluations/answer-length-distractors-2026-12-13]].

---

## TASK-1329: Judged preview of 10 rewrites per language

**Status:** [?] Blocked — needs an OpenRouter key whose limit allows the judge's calls (owner), and the owner's go-ahead to spend on it
**Feature:** answer-length-distractors
**Type:** test
**Complexity:** S (1-3h)
**Depends On:** none

**Description:**
Run `PYTHONPATH=. python scripts/regenerate_long_answer_distractors.py --preview 10` with the distractor-plausibility judge on, where the production OpenRouter key is set. The 6-question preview without the judge had 2 doubtful sets (a near-paraphrase of the answer; choices that no longer answer a "what does this word mean" question). This preview shows how many sets the judge rejects and whether the survivors read well.

**Acceptance Criteria:**
- [ ] 30 sets (10 per language) printed with old and new choices and every rejection reason
- [ ] The owner has read them, and says whether the three kinds of doubtful set above get through
- [ ] The rate of "failed after 3 attempts" is recorded in [[evaluations/answer-length-distractors-2026-12-13]]

**Technical Notes:**
`LLM_CALLS_DB_LOGGING=false`. The judge sends no `max_tokens`, so OpenRouter reserves up to 65,536 tokens per call; a key with less than that left refuses every call (see TASK-1332).

**Files to Create / Modify:**
- `wiki/evaluations/answer-length-distractors-2026-12-13.md` — the results

**Verification:**
The command prints 30 sets and a count line such as `{'preview ok': N, 'failed': M}`; no row of `questions` changes (`updated_at` unchanged).

---

## TASK-1330: First live batch of 50

**Status:** [?] Blocked — after TASK-1329 and the owner's go-ahead
**Feature:** answer-length-distractors
**Type:** infra
**Complexity:** S (1-3h)
**Depends On:** TASK-1329

**Description:**
Run `--apply --limit 50 --out run1.jsonl` and have the owner read the old and new choices. The owner also decides whether the 43 questions with learner attempts are included (their stored `selected_answer` keeps the old text).

**Acceptance Criteria:**
- [ ] 50 questions rewritten or skipped with a stated reason; `run1.jsonl` kept
- [ ] The owner has read the 50 and approves the quality, or runs `--restore run1.jsonl --apply`
- [ ] The dry run's flagged count drops by the number written

**Technical Notes:**
The script re-reads every row before its update and skips one that changed. `--restore` only puts back a row that still holds the new choices.

**Files to Create / Modify:**
- none (live data only); keep the JSONL with the wiki evaluation page

**Verification:**
Re-run the dry run: flagged count = 695 minus the rewrites. `SELECT choices, answer FROM questions WHERE id = '<id>'` shows the answer unchanged and in the same slot.

---

## TASK-1331: Rewrite the remaining flagged questions in batches

**Status:** [?] Blocked — after TASK-1330
**Feature:** answer-length-distractors
**Type:** infra
**Complexity:** M (3-8h)
**Depends On:** TASK-1330

**Description:**
Run the remaining flagged questions (about 645) in batches of 100 to 200, one language at a time, reading a sample of each batch.

**Acceptance Criteria:**
- [ ] Dry-run count is 0, or the remainder is listed with the reason each could not be rewritten
- [ ] One JSONL per batch kept; sample of 10 per batch read by the owner
- [ ] Final count recorded in [[evaluations/answer-length-distractors-2026-12-13]]

**Technical Notes:**
Questions the script gives up on after 3 attempts stay flagged; review them by hand.

**Files to Create / Modify:**
- `wiki/evaluations/answer-length-distractors-2026-12-13.md` — final numbers

**Verification:**
`PYTHONPATH=. python scripts/regenerate_long_answer_distractors.py` prints `flagged 0` (or the listed remainder).

---

## TASK-1332: Give the distractor judge a token cap

**Status:** [ ] Not Started
**Feature:** answer-length-distractors
**Type:** bug
**Complexity:** XS (<1h)
**Depends On:** none

**Description:**
`judge_distractor_plausibility` (and the other judges) call the model without `max_tokens`, so OpenRouter reserves up to 65,536 tokens per call. With a key whose remaining limit is below that, every judge call is refused with HTTP 402, and in serving mode the judge fails open (the question is accepted unjudged). Set a cap sized to the judge's real output.

**Acceptance Criteria:**
- [ ] Each judge call passes a `max_tokens` sized to its output (measure the largest real response, add headroom)
- [ ] A test asserts the cap is passed
- [ ] A capped key (about 40,000 tokens left) can still run the judge

**Technical Notes:**
Look at `services/exercise_generation/judges/base.py` for the shared call. Reasoning models count thinking tokens in `max_tokens`; check each judge's model before choosing the number.

**Files to Create / Modify:**
- `services/exercise_generation/judges/base.py` — pass `max_tokens`
- `tests/` — a test for the cap

**Verification:**
`python -m pytest -q tests -k judge`; run one judge call on a key with a low remaining limit.

---
