---
title: "ADR-094: The stated level stands in for a measured ability, and a placement measures it"
status: accepted
date: 2026-12-27
---

# ADR-094: The stated level stands in for a measured ability, and a placement measures it

## Context

A walkthrough as an HSK 7 / JLPT N2 learner ([[reviews/learner-walkthrough-hsk7-n2-2026-12-27]], items 3 to 8 and 10) found
that the level given in the welcome only chose where the placement opens. Tests were picked at rating 1200, pre-study
called 水 and 生活 new, and 193 flashcards were due, 想 and 可以 first. The placement measured the vocabulary well, but its result
was not used either (ADR-059 decision 6, waiting for OQ33 and PQ19). The owner asked on 2026-12-27 for these items to be fixed.

## Decision

1. **One ability figure, in this order:** the measured ability (`user_calibration_state`, mode `definition`); else the one
   the stated level stands for (`services/stated_level.py` `ABILITY_ZIPF`, SQL twin `stated_level_zipf`); else what was
   used before (5.0 in pre-study, the crossing estimate in test selection). "I'm not sure" has no figure. Known-word
   skipping still uses nothing for a beginner without a measurement ([[decisions/ADR-093-day-fits-its-minutes]]).
2. **The figures are measured for HSK and JLPT** by `scripts/measure_level_ability.py`: the ability whose curve best fits a
   learner who knows nearly all words of the levels below, 90% of their own and 35% of the next. These shares are
   an assumption. N1 is held at 3.25. CEFR figures are assumed, because the app has no CEFR word list.
3. **A placement measures the ability** (answers OQ33 and PQ19; revises ADR-059 decision 6). Its meaning answers join the
   `definition` pool when it has a result and was not answered too fast. A pool with a placement is fitted with a
   likelihood that knows about "I don't know" (`_fit_ability_with_skips`). `finish()` then stores the ability and calls the
   guarded rating writer.
4. **Untested ratings start at the stated level** (`seed_skill_ratings_from_stated_level`, audited as `stated_level_seed`)
   when the level is saved. A rating with a test behind it, and a learner with a measured ability, are left alone. The seed does not
   use up the writer's one change a week.
5. **A word met only in a text is not "tested".** Its row may raise the frequency prior, never lower it: comprehension
   questions say little about one word. Tested means an answer about the word itself: an exercise or drill, a placement, or the
   learner's own "I know this".
6. **New flashcards of known words are not shown** (`known_new_cards`) and no new ones are made. A card reviewed once keeps its
   schedule. A card comes back by itself when the word is missed.
7. **The level is shown and changed on Me.** A change seeds the untested ratings, rebuilds today's session, and makes the
   next placement start again if one is open at another level (only while a start is left today).

## Consequences

- A learner gets suitable material before any measurement. A wrong stated level is corrected by the first placement.
- Someone who overstates their level sees fewer new words until they miss some or take the placement. The row on Me is
  the way back.
- An existing learner's ratings are seeded only when they next change their level, or by a placement.
- Two ability curves exist in Calibration: pools without a placement keep the old two-parameter fit.
- The two tables of level figures must stay equal; `tests/test_stated_level.py` compares them.
- Test selection and the seed need `migrations/stated_level_ability.sql`. The code works without it, on the old rules.

## Alternatives Considered

- **Write a knowledge row for every word below the level.** Rejected by ADR-051 for placements: it stores guesses as
  evidence, and a changed level would leave them behind.
- **Delete the flashcards of known words.** Not reversible, and the word may still be missed.
- **Keep the old two-parameter fit for placements.** On real answers with many skips it gave no result or values far too high.
