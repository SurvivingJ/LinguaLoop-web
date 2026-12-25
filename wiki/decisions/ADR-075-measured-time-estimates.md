---
title: "ADR-075: Budget flashcards and dual translation with measured minutes, not hand-set seeds"
status: accepted
date: 2026-12-01
---

# ADR-075: Budget flashcards and dual translation with measured minutes, not hand-set seeds

**Status: ACCEPTED 2026-12-01 and APPLIED to the live database the same day (Python still to be deployed by the owner).**
*Numbering: written and applied as ADR-072. Main took ADR-072 to ADR-074 for the dual-translation decisions, so this was renumbered ADR-075 at the merge. The live database still says "(ADR-072)" in the `test_time_estimate(text)` body comment and function comment; those are left as applied.*
Owner decisions (2026-12-01): minimum of **8** samples; **use the measured value as it is, no blend with the seed**;
tests left alone for now; weekly counts left alone ("as more comes due the session will naturally fill up");
flashcards split into **10-card blocks, spread evenly over every gap** (start, after each test, end), and never
between a pre-study block and its test.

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
3. **The measurement is the estimate (no blend).** Fewer than **8** samples keeps the seed; otherwise the p75 itself,
   clamped to `[0.25, 3 x seed]` so one odd week cannot zero or explode a plan. (An earlier draft blended it with the
   seed at weight 3; the owner chose "use approved measured weights, don't blend with guess".) The SQL
   `test_time_estimate(text)` and the Python `_test_time_estimate` read the stored estimate for flashcards and dual
   translation, after the test-type P50 and before the seed.
4. **A high-ish quantile (p75).** A plan that is a little long beats one the learner cannot finish.
5. **The test account is never a sample.** `time_estimate_excluded_users` (seeded with the dedicated test account) plus
   any `@testing-linguadojo.com` email, through one predicate `is_time_estimate_excluded(uuid)`. The existing nightly
   refresh gets the same predicate (its live body was verified equal to its repo file on 2026-12-01).
6. **Tests are left alone.** Their minutes stay on the seeds until the nightly P50 job has 30 samples per type (now
   excluding the test account).
7. **Weekly counts are left alone.** Honest, shorter slots leave a day under-filled; the owner accepts that.
8. **Flashcards are 10-card blocks, spread evenly over every gap.** `_FLASHCARD_CARDS_PER_BLOCK` and the SQL
   `c_cards_per_block` go 15 -> 10; the seed is 10 cards at the old ~28 s a card (4.7 min). With T tests there are
   T + 1 gaps (start, after the first test, ..., after the last); m blocks are divided across them, block k going to
   gap floor(k x (T + 1) / m) (`_interleave_flashcards`). 4 blocks and 3 tests give `F T F T F T F`; 8 blocks give two
   per gap; 2 blocks and 6 tests give one at the start and one after the third test. With no tests the other items
   are the anchors. Pre-study is inserted directly before its test after this step, so a block never sits between a
   pre-study block and the test it prepares (`tests/test_flashcard_blocks_and_measured_minutes.py` pins it across the
   whole queue builder).

## Consequences
- Easier: flashcards and translation can be planned at all; the plan stops over-stating how long they take;
  the estimates keep correcting themselves as the app gets more learners.
- Harder: a thin sample (two accounts today) moves little, by design; the draft adds two tables and three
  functions; the dual-translation pool query already runs once per build and is not made heavier here.
- Constrained: `Config.TEST_TYPE_MINUTES`, the SQL seed and `routes/study_session.py::_FLASHCARD_CARDS_PER_BLOCK`
  stay a mirrored set (`tests/test_time_estimates.py` pins the draft's constants to them).
- Open: whether per-learner estimates are worth it; whether tests should use measured minutes too (the patched
  nightly function only excludes the test account for them); how to treat a learner who has never reviewed a
  card (the owner had none until 2026-12-01, so the card figure comes from one sitting).
- Open, found 2026-12-01 while applying: **the existing nightly `refresh_practice_time_estimates()` cannot have
  succeeded.** It rounds `percentile_cont(...) / 60000.0` (double precision), and `round(double precision, integer)`
  does not exist (reproduced with a read-only SELECT); all 11 `dim_test_types` and all 26 `dim_exercise_types` rows
  have no stored median. The patched copy in `measured_time_estimates.sql` carries the same expression, so it still
  fails and changes nothing. It was left unfixed on purpose: a working job would start feeding stored medians into
  the planner's test minutes, which the owner asked to leave alone (TASK-1305 asks for the decision).
  **Repaired and live 2026-12-23** without the test half (`migrations/nightly_time_estimates_and_frame_bands.sql`),
  so test minutes are still not measured; that part of the question stays open.
- At the first run the planner's measured values are 0.33 min per 10-card block (52 reviews, 2 s a card) and 1.54
  min per translation passage (**8 samples, exactly the minimum**). Both come from the owner's account, so one
  learner's pace decides them until more accounts have history.

## Alternatives Considered
- **Just lower the seeds by hand** (flashcards 0.7, translation 1): cheapest, but the same guess with new numbers
  and no way to follow real use.
- **Use the median instead of p75:** under-budgets slow days.
- **Blend the measurement with the seed** (weight 3): steadier on a thin sample, but with a seed 10 times too high
  it would still budget a block at about 1.3 minutes instead of 0.33; the owner chose the measurement.
- **Replace the seed once n >= 30 (the existing rule):** a jump from a guess to a thin sample; nothing at all
  below 30, which is where every type is today.
- **Exclude the test account by email only:** a bot logged in on another address would slip through; by id only
  would need a migration for each new test account. Both are used.
- **Wire it before the counts are decided:** accepted by the owner on 2026-12-01 with the counts left alone.

## Built and applied
`services/time_estimates.py` (the reference arithmetic) and `scripts/audit_time_estimates.py` (read-only report, test
account excluded); `migrations/measured_time_estimates.sql` and `migrations/flashcard_block_size_10_build_daily_session.sql`
(**both applied 2026-12-01**); `services/study_plan_service.py` (the Python mirror and the nightly job), `web/scheduler.py`
(04:07 UTC), `services/study_session/queue.py` (blocks and interleave); `tests/test_time_estimates.py`,
`tests/test_flashcard_blocks_and_measured_minutes.py`.

Applied in this order, each behind a drift guard, then verified:
1. `measured_time_estimates.sql`: `test_time_estimate(text)` now md5 `b6871321…`, nightly refresh md5 `26a92cc4…`
   (both LF-normalised and equal to the file); the test account excluded and the owner counted; both new tables have
   RLS on and no client grants; the four functions are executable by `service_role` only.
2. **First run failed**: `percentile_cont` returns double precision and `round(double precision, integer)` does not
   exist. The error came before any write; the function was re-applied with `::numeric` casts (the file now has them
   and a test pins them) and then ran: flashcards `n 52, measured, 0.33`, translation `n 8, measured, 1.54`, 50 and 12
   test-account rows excluded.
3. `build_daily_session` block size 15 -> 10 by a guarded in-place edit; new LF md5 `add7bdbe…`, `SECURITY DEFINER`,
   `search_path = public, pg_temp`, `service_role` only. A live call for the test account returned
   `surface_pool {flashcards: 4, dual_translation: 174}` and `surface_counts {flashcards: 4, dual_translation: 3}`.

**Deploy window:** until the Python is deployed, the old queue builder still splits cards in 15s while the SQL counts
blocks of 10 and the Python planner mirror still reads the seed. That only under-serves a few cards.
