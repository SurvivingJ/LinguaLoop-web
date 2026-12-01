---
title: "ADR-072: Budget flashcards and dual translation with measured minutes, not hand-set seeds"
status: proposed
date: 2026-12-01
---

# ADR-072: Budget flashcards and dual translation with measured minutes, not hand-set seeds

**Status: PROPOSED.** Prepared, not implemented. The owner said (2026-12-01): "prep 3 but we won't
implement yet (make sure it excludes the test account)". Nothing in the running app uses it.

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
   (a surface is never requested beyond its pool; applied 2026-12-01) and TASK-1304 (tests' carry-over capped),
   all done. Then wire measured minutes.
2. **Measure surfaces.** `refresh_measured_time_estimates()` computes flashcards (15 x the per-card p75) and
   dual translation (the per-passage p75) from `study_time_ledger` over 60 days into
   `surface_time_estimates`. Skipped items have no ledger row, so they are never zero-second samples.
3. **Blend, do not replace.** `estimate = (n x observed + 10 x seed) / (n + 10)`; fewer than 10 samples keeps
   the seed; clamped to `[0.25, 3 x seed]`. The planner reads the stored estimate where it reads the seed today.
4. **A high-ish quantile (p75).** A plan that is a little long beats one the learner cannot finish.
5. **The test account is never a sample.** `time_estimate_excluded_users` (seeded with the dedicated test
   account) plus any `@testing-linguadojo.com` email, through one predicate `is_time_estimate_excluded(uuid)`.
   The existing nightly refresh gets the same predicate.
6. **Plan to real capacity afterwards.** Shorter honest slots leave a 15- or 30-minute day under-filled
   (the owner studies about 36 minutes a week against a 105-minute plan); weekly counts must be re-sized, a
   separate decision.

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
- **Wire it now:** declined by the owner; the counts and capacity decisions come first.

## Prepared (nothing live uses it)
`services/time_estimates.py` (the arithmetic), `scripts/audit_time_estimates.py` (read-only seed-versus-measured
report, test account excluded), `migrations/measured_time_estimates.sql` (NOT APPLIED),
`tests/test_time_estimates.py`.
