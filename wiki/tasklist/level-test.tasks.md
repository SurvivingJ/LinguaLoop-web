---
title: "Level Test — Task Breakdown"
feature: level-test
prose_page: ../features/level-test.md
tech_page: ../features/level-test.tech.md
total_tasks: 3
done: 0
---

# Level Test — Task Breakdown

---

## TASK-1399: Level test — every meaning and reading of an exam level

**Status:** [?] Waiting (code written and tested; needs the migration applied and a deploy)
**Feature:** level-test
**Type:** feature
**Complexity:** L (1-2d)
**Depends On:** none

**Description:**
A learner picks an HSK or JLPT level and is asked every word of it, meaning then reading, and sees what is
known of the level ([[decisions/ADR-095-level-test-asks-every-word]]).

**Acceptance Criteria:**
- [x] SQL, service, routes, page, links and practice admission, with tests.
- [ ] `migrations/calibration_level_test.sql` applied to the live database (owner approval).
- [ ] Deployed; one Chinese and one Japanese word of each question kind answered on the live page.

**Technical Notes:**
Apply the migration before the deploy. It adds a session mode and functions, and redefines
`calibration_placement_candidates`. Rollback: `migrations/calibration_level_test_rollback.sql`.

**Files to Create / Modify:**
See [[features/level-test.tech]].

**Verification:**
`python -m pytest tests/test_calibration_level_sql.py tests/test_level_test.py tests/test_placement_admission.py`;
then `tests/sql/check_function_acls.sql` on the live database after applying (every result set empty).

---

## TASK-1400: More of each level can be asked

**Status:** [?] Waiting (owner approval: live data)
**Feature:** level-test
**Type:** infra
**Complexity:** L (1-2d)
**Depends On:** TASK-1399

**Description:**
Listed words with no English definition get no meaning question for an English reader. In samples of 60 words
per level on 2026-12-28 (live, read-only), an English definition existed for 29 (HSK 1) and 19 (HSK 6), and in
every case that had one the word was in the question pool; the gap is missing definitions. Chinese definitions
existed for all 60. Separately, some words lack a reading question because `calibration_anchor_pool` is stale
(for example 13 of 60 HSK 1 words).

**Acceptance Criteria:**
- [ ] English definitions written for listed Chinese words that lack one (the `cross-language-glosses` skill).
- [ ] Question pool refreshed and foils built
  (`scripts/build_calibration_distractor_cache.py --refresh-pool --apply`).
- [ ] The level page's "no meaning question" and "cannot be asked yet" counts fall accordingly.

**Technical Notes:**
The level page reports the exact counts per level once TASK-1399 is live; use them to size the job.

**Files to Create / Modify:**
- none in the repository (data).

**Verification:**
Open `/level-test` for Chinese and compare the counts before and after.

---

## TASK-1401: Level test answers count in My vocabulary

**Status:** [?] Waiting (code written and tested; needs the owner's yes for the live database)
**Feature:** level-test
**Type:** bug
**Complexity:** S (1-3h)
**Depends On:** none

**Description:**
A fully right level-test word is rated known, a half-right one shows as seen, and the level's range appears on
the "Your path" card ([[decisions/ADR-095-level-test-asks-every-word]], revised 2026-12-30).

**Acceptance Criteria:**
- [x] SQL, page and tests.
- [ ] `migrations/calibration_level_evidence.sql` applied to the live database.
- [ ] `migrations/calibration_level_evidence_backfill_dry_run.sql` run again, then
  `migrations/calibration_level_evidence_backfill.sql`. Dry run on 2026-12-30: 291 raised, 44 added.

**Technical Notes:**
Apply in that order. If any word shows as right and unchanged with an old rating under 0.75, it was missed and
then got right before the first file was applied: look at it before the backfill.

**Files to Create / Modify:**
See [[features/level-test.tech]].

**Verification:**
`python -m pytest tests/test_calibration_level_sql.py` and `npx vitest run tests/unit/knowledge-page.test.js`;
after applying, the dry run shows nothing left to raise or add.

---
