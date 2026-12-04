---
title: "ADR-078: A learner can mark a word known in prestudy, and the estimate treats it as known"
status: accepted
date: 2026-12-04
---

# ADR-078: A learner can mark a word known in prestudy, and the estimate treats it as known

## Context
The word prime drills every linked word below p_known 0.75 ([[features/test-prestudy]] "Which words"). The only way a
learner could change that list was the opposite one: "I don't know this — add to study". A learner who already knows a
word the app thinks is new (the prior is a frequency guess, [[decisions/ADR-047-basic-word-knowledge-prior]]) had to
drill it, answer correctly five times, and was told nothing had been learned about them.

Owner, 2026-12-04: *"In prestudy mode, you should be able to mark words as known, so you don't need to prestudy them and
we update our info about your knowledge of them."* Answers to the design questions: treat the word as **fully known**;
offer the button in the prime as well as the preview; no spot-check of marked words in the readiness check.

## Decision
1. **Where.** The word popover on the preview ("I already know this", on any word whose estimate is below 0.9; "Undo" while the
   mark is not yet sent; a "Marked as known" tag afterwards), and the dock of every main-prime item ("I already know this
   word"). Not in the post-test follow-up, not in the extra round after a failed readiness check.
2. **What it writes.** A self-report is its own evidence kind, like placement ([[features/vocab-placement.tech]] §10):
   `update_vocabulary_from_self_report_batch` sets `p_known = GREATEST(current, 0.90)` (the `known` band), status
   `bkt_status(p)`, bumps the new counter `user_vocabulary_knowledge.self_report_known` and `evidence_count`, and never touches
   `word_test_correct` / `word_test_wrong`. It only raises an estimate. An explicit "known" supersedes an earlier
   `user_marked_unknown`. Senses outside the test's language are ignored.
3. **What it does not do.** The Python caller runs **no side effects**: no ladder admission, no flashcards, and no frequency
   inference (`bkt_infer_from_frequency`, which raises the floors of common words when a rarer word reaches 0.90). A claim that no
   exercise has checked should not move estimates of other words. Turning inference on later is one call in
   `VocabularyKnowledgeService.update_from_self_report_batch`.
4. **The last statement wins.** The evidence route skips the answers, exercise attempts, next-day reviews, generation requests
   and intro-drill admission of any sense named in `metrics.marked_known_sense_ids`, so a wrong answer given before the mark
   cannot pull the estimate back below 0.9.
5. **When it is sent.** A mark made on the preview stays local (so Undo is free) and is sent in one
   `POST /api/tests/<id>/prestudy/known` when the learner leaves the preview; a mark made in the prime is sent at once; a mark that is
   not sent when the page closes is sent with `keepalive`. A send the server reports as not saved stays pending and goes out again with the next one.
6. **Measurement.** `prestudy_sessions.marked_known_senses` records the marked words; the unknown-share snapshot and the plan mode are
   not recomputed ([[features/test-prestudy]] "Measurement").

## Consequences
- The word leaves the drill, the word list and the unknown highlights at once; the daily-session plan and the knowledge report read the stored row, so
  the unknown share for later tests drops too. No change to `drill_sense_ids` or its JS twin.
- A learner can overclaim. The estimate corrects itself through the usual evidence (test questions, the word quiz, the ladder), because
  p_known 0.90 is a starting point for BKT, not a lock. Self-reported words are identifiable by `self_report_known > 0 AND word_test_correct = 0`.
- The migration is applied (2026-12-04). Had it not been, `POST .../known` would answer `saved: false`, the page would keep the marks for the visit, and the
  session record would be written without `marked_known_senses`.

## Alternatives Considered
- **Count it as a correct word-test answer.** Rejected: from p 0.3 it reaches only about 0.63, so the word would stay in the drill, and it would inflate the "directly checked" counters.
- **A floor of 0.80 (`probably_known`).** Proposed first because it stays below the 0.90 line that fires frequency inference; the owner chose fully known.
- **Spot-check one marked word in the readiness check.** Declined by the owner (extra drill time).
- **Write each mark when tapped.** Rejected for the preview: Undo would need the inverse write, and the estimate is a floor, not a delta.
