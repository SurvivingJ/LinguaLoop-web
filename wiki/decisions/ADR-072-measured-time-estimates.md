---
title: "ADR-072: Budget flashcards and dual translation with measured minutes, not hand-set seeds"
status: accepted
date: 2026-12-01
---

# ADR-072: Budget flashcards and dual translation with measured minutes, not hand-set seeds

**Status: ACCEPTED 2026-12-01 (design); wired in code, migrations written, NOT yet applied to the live database.**
Owner decisions (2026-12-01): minimum of **8** samples; tests left alone for now; weekly counts left alone ("as more
comes due the session will naturally fill up"); flashcards split into **10-card blocks spread between the tests**
("10 to start, then 10 after a test"). The blend's prior weight was not answered ("what are you talking about");
**3** is in the code as a default and is one constant to change (`services/time_estimates.py` and the SQL default).

## Context
The daily planner ranks every planned slot by `skill_value / minutes` and fills the day's test budget from
the top ([[features/study-plans.tech]], "How a non-test surface is planned"). The minutes are hand-set seeds:
`Config.TEST_TYPE_MINUTES` and the SQL `test_time_estimate` — 7 for a flashcards block (15 cards), 12 for a
dual-translation passage, 5–6 for tests.

Measured on 2026-12-01 from `study_time_ledger`, `test_attempts` and `exercise_attempts` (the owner's account;
the test account excluded):

| Slot | Seed | Measured median (p90) | Sample |
|---|---|---|---|
| Flashcards block | 7 min | about 0.5 min (2.0 s a card, p90 3.9 s) | 52 reviews, one sitting |
| Dual-translation passage | 12 min | 60 s (149 s) | 8 |
| Listening / reading test | 5 / 6 min | 1.45 / 1.67 min (4.1 / 5.1) | 21 / 18 |
| Pre-study block | 3–7 min | 2.4 min (10) | 4 |

Two surfaces are overestimated 10–14 times, tests about 3 times, so the surfaces rank last and are never
planned. The nightly job that should replace the seeds (`refresh_practice_time_estimates`) has never stored a
value: it needs 30 samples per type in 30 days, and it never covered flashcards or translation at all because
they are not `dim_test_types` rows. A replay of the owner's real week showed that honest minutes alone fix the
ranking but, without the two fixes below, over-request cheap flashcards (21 blocks against a pool of 3) and
crowd tests out entirely, so this decision follows them.

A scripted run on the test account rated flashcards at 1 second each. That is why the test account must
never be a sample. The existing nightly job has no exclusion either, so it would fold those clicks into the
stored medians once it had enough samples.

## Decision
1. **Order.** After [[tasklist/planner-surface-fixes.tasks]] TASK-1298 (surfaces no longer carried over), TASK-1299
   (a surface is never requested beyond its pool; applied 2026-12-01) and TASK-1304 (tests' carry-over capped), all
   done.
2. **Measure surfaces.** `refresh_measured_time_estimates()` computes flashcards (per-card p75 x 10 cards) and dual
   translation (the per-passage p75) from `study_time_ledger` over 60 days into `surface_time_estimates`; run nightly
   at 04:07 UTC. Skipped items have no ledger row, so they are never zero-second samples.
3. **Blend, do not replace.** `estimate = (n x observed + w x seed) / (n + w)` with **w = 3**; fewer than **8** samples
   keeps the seed; clamped to `[0.25, 3 x seed]`. The SQL `test_time_estimate(text)` and the Python
   `_test_time_estimate` read the stored estimate for flashcards and dual translation, after the test-type P50 and
   before the seed.
4. **A high-ish quantile (p75).** A plan that is a little long beats one the learner cannot finish.
5. **The test account is never a sample.** `time_estimate_excluded_users` (seeded with the dedicated test account) plus
   any `@testing-linguadojo.com` email, through one predicate `is_time_estimate_excluded(uuid)`. The existing nightly
   refresh gets the same predicate (its live body was verified equal to its repo file on 2026-12-01).
6. **Tests are left alone.** Their minutes stay on the seeds until the nightly P50 job has 30 samples per type (now
   excluding the test account).
7. **Weekly counts are left alone.** Honest, shorter slots leave a day under-filled; the owner accepts that.
8. **Flashcards are 10-card blocks, spread through the session.** `_FLASHCARD_CARDS_PER_BLOCK` and the SQL
   `c_cards_per_block` go 15 -> 10; the seed is 10 cards at the old ~28 s a card (4.7 min). The first block leads;
   with m blocks and T tests, block j follows test ceil(j x T / m) (`_interleave_flashcards`); with no tests the
   other items are the anchors.

## Consequences
- Easier: flashcards and translation can be planned at all; the plan stops over-stating how long they take;
  the estimates keep correcting themselves as the app gets more learners.
- Harder: a thin sample (two accounts today) moves little, by design; the draft adds two tables and three
  functions; the dual-translation pool query already runs once per build and is not made heavier here.
- Constrained: `Config.TEST_TYPE_MINUTES`, the SQL seed and `routes/study_session.py::_FLASHCARD_CARDS_PER_BLOCK`
  stay a mirrored set (`tests/test_time_estimates.py` pins the draft's constants to them).
- Open: whether per-learner estimates are worth it; whether tests should be blended the same way (the patched
  nightly function only excludes the test account for them); how to treat a learner who has never reviewed a
  card (the owner had none until 2026-12-01, so the card figure comes from one sitting).

## Alternatives Considered
- **Just lower the seeds by hand** (flashcards 0.7, translation 1): cheapest, but the same guess with new numbers
  and no way to follow real use.
- **Use the median instead of p75:** under-budgets slow days.
- **Replace the seed once n >= 30 (the existing rule):** a jump from a guess to a thin sample; nothing at all
  below 30, which is where every type is today.
- **Exclude the test account by email only:** a bot logged in on another address would slip through; by id only
  would need a migration for each new test account. Both are used.
- **Wire it before the counts are decided:** accepted by the owner on 2026-12-01 with the counts left alone.

## Built (not applied to the live database)
`services/time_estimates.py` (the reference arithmetic) and `scripts/audit_time_estimates.py` (read-only report, test
account excluded); `migrations/measured_time_estimates.sql` and `migrations/flashcard_block_size_10_build_daily_session.sql`
(both NOT APPLIED); `services/study_plan_service.py` (the Python mirror and the nightly job), `web/scheduler.py`
(04:07 UTC), `services/study_session/queue.py` (blocks and interleave); `tests/test_time_estimates.py`,
`tests/test_flashcard_blocks_and_measured_minutes.py`.
