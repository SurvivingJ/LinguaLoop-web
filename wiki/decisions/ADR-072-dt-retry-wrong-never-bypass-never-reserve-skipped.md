---
title: "ADR-072: Dual translation re-serves what was got wrong, never what was skipped, and never skips the repair pass"
status: accepted
date: 2026-11-30
---

# ADR-072: Dual translation re-serves what was got wrong, never what was skipped, and never skips the repair pass

## Context
Owner review of their own account on 2026-11-30 (14 submissions, all Japanese): the app was not giving
retries of passages they got wrong, it did re-serve passages they had skipped (`GET /next` step 3), and the guided repair
pass was skipped on 4 of 8 grades because a score of 1 in any dimension bypassed it
(`planner.plan`: "any value in `scores` equals 1", or 5 or more flagged sentences). A passage graded once
was never offered again unless the learner pressed "Translate an earlier passage again" (`reserve=1`).

## Decision
1. **Retries.** `GET /next` re-serves a passage the learner translated and got wrong, ahead of new windows
   (step 0b, after resuming an open passage). Due when the latest grade's band is at or below `DT_RETRY_BAND_MAX`
   (default 3), at least `DT_RETRY_AFTER_HOURS` (default 20) have passed since that grade, and the learner has
   fewer than `DT_RETRY_MAX_GRADES` (default 3: the first try plus two retries) graded tries on it. Oldest grade
   first. The answer carries `retry: true` and `repeat_of`, so a retry is recorded as a repeat at submit: its
   errors stay out of the error profile, the repair queue and target-word evidence, as for `reserve`.
   `DT_RETRY_WRONG=false` turns it off.
2. **Skipped passages are never served again.** Step 3 of the selection (a passage served and never graded)
   is removed. A passage the learner skips while doing a retry is not retried again. In the repair queue, a
   sentence skipped in **daily practice** (the explicit "Skip this sentence"; closing the sheet is not a skip, amended by [[decisions/ADR-073-dt-entry-choice-and-review-ahead]]) is retired (`queue_status='retired'`) instead of returning
   tomorrow. A sentence the repair pass closed without the learner reaching it (closed early, stale session)
   is still queued: it is unresolved, not a decision to skip.
3. **The repair pass is never bypassed by default.** `DT_REPAIR_BYPASS_FLAGGED` defaults to 0 (never) and the
   score-of-1 rule is behind `DT_REPAIR_BYPASS_ON_BAND_ONE` (default false). With bypass off, a grade with many
   flagged sentences still gets at most `DT_REPAIR_MAX_TARGETS` (3) repair steps; the other flagged sentences
   are shown directly and queued for daily practice.

## Consequences
- A learner who keeps getting a passage wrong sees it up to three times in all, at least 20 hours apart, and
  those retries come before new passages. Tuning is by environment variable; no migration.
- `dt_next_inputs` was not changed (migration rules): the number of graded tries is read with two small
  queries, only when a retry is due. A failure of that read serves something new instead.
- The "Skip this passage" button now means "never again" for that passage.
- Learners with a band-1 dimension (typically a meaning inversion) now go through the hint ladder instead of
  being shown the answers at once.
- Retired daily-practice skips cannot be recovered by the learner.

## Alternatives Considered
- **Count graded tries in the RPC** (`dt_next_inputs`): one fewer read, but a migration of a live function
  for a counter; deferred.
- **Spacing that grows with each try:** needs the same count; the fixed 20-hour wait plus a cap of three
  tries was simpler.
- **Keep bypass for band 1 only for the lowest age tiers:** not requested; the switch exists if wanted.
- **Serve retries only every Nth call** (as error cards are): rejected, the owner asked for the wrong ones
  to come back; the cap and wait bound the volume.
