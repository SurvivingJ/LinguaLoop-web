---
title: "Planner: flashcards and translation reach the daily queue — Task Breakdown"
feature: planner-surface-fixes
prose_page: ../pages/study-session.md
tech_page: ../features/study-plans.tech.md
total_tasks: 8
done: 7
last_updated: 2026-12-01
---

# Planner: flashcards and translation reach the daily queue — Task Breakdown

TASK-1298 to TASK-1305. Background: on 2026-12-01 the owner asked why flashcards never reached the daily
queue (log entry "Do flashcards make it into the daily queue?"). Findings: a surface the planner never reached
kept growing through the weekly carry-over (flashcards 7 -> 21 blocks a week against a 105-minute week); the
daily pass could request more blocks than the learner had cards for and the dropped blocks' minutes were lost;
and the planner budgets with seeds that are 10–14 times too high for these two surfaces. The owner chose
"do fixes 1–2, prep 3 but do not implement yet, and make sure it excludes the test account".
Decision for the third: [[decisions/ADR-075-measured-time-estimates]] (proposed).

---

## TASK-1298: Surfaces are not carried over from one week to the next

**Status:** [x] Done (2026-12-01, repo)
**Feature:** planner-surface-fixes
**Type:** bug
**Complexity:** S (1-3h)
**Depends On:** none

**Description:**
`_carry_over_tests` added half of every unfinished slot to next week's target, flashcards and dual translation
included. A surface that is never reached is never finished, so `next = base + 0.5 x last` climbs toward twice the
base. It now skips `PLANNABLE_SURFACE_SKILLS`. Flashcards need no second count (an unfinished review is still due);
dual translation is re-asked at the template number.

**Acceptance Criteria:**
- [x] Flashcards and dual translation never exceed the allocator's own ceiling (1.5 x template) across eight idle weeks.
- [x] Tests still carry over (a separate decision, TASK-1304).
- [x] The old rule is shown to leave the ceiling, so the test is not vacuous.

**Technical Notes:** `services/study_plan_service.py::_carry_over_tests`. The current week's stored plan is not
recomputed; it corrects itself when next week is computed (Sunday 23:00 UTC) or on a manual recompute.

**Files to Create / Modify:**
- `services/study_plan_service.py` — skip surfaces in the carry-over.
- `tests/test_surface_carry_over.py` — eight cases including a multi-week replay on the failing account's template.

**Verification:** `pytest tests/test_surface_carry_over.py` (8 passed).

---

## TASK-1299: A surface is never requested beyond what it can deliver

**Status:** [x] Done (2026-12-01, repo and live)
**Feature:** planner-surface-fixes
**Type:** bug
**Complexity:** M (3-8h)
**Depends On:** none

**Description:**
`build_daily_session` read a surface's pool (due flashcards / 15, servable passages) only at hydration, after the
greedy pass. The pass could reserve 21 flashcard blocks for a pool of 3; hydration dropped 18 and their minutes
were lost. The pool is now computed before budgeting into `pg_temp.surface_pool`, the candidates are capped at
`LEAST(weekly remaining, pool)`, hydration keeps the same pool as a safety clamp, and `surface_pool` is stored in
`daily_session_targets`. The migration is a patch of the live body (checked by md5, CRLF-normalised).

**Acceptance Criteria:**
- [x] Only nine old lines change; the two pool queries are moved verbatim (`tests/test_surface_pool_cap_sql.py`).
- [x] The rollback file is the previous live body byte for byte; the migration refuses to run on a drifted function.
- [x] Both files parse with the PostgreSQL parser (`pglast`) and pass the migration security lint.
- [x] Applied to the live database with the owner's go-ahead (migration `surface_pool_cap_build_daily_session`); VERIFY AFTER true, true: the stored body's LF-normalised md5 is `a6996f44…` (the file's), `SECURITY DEFINER`, `search_path=public, pg_temp`, executable by `service_role` only.
- [x] End to end: the live RPC called for the test account returns `surface_pool {flashcards: 3, dual_translation: 174}` and an unchanged test plan.
- [x] Older files archived per `migrations/CLAUDE.md`: only `build_daily_session_dt_agreed.sql` (the sole object it defined) moved to `migrations/archive/`; the four multi-object files stay.

**Technical Notes:** `test_service._log_hydration_shortfalls` no longer logs a shortfall for an empty surface pool
(it is not requested); read `surface_pool` instead. The dual-translation pool query now runs on every build for a
learner whose week plans it. Does not make a surface more likely to be chosen (ADR-075).

**Files to Create / Modify:**
- `migrations/surface_pool_cap_build_daily_session.sql` — applied 2026-12-01.
- `migrations/surface_pool_cap_build_daily_session_rollback.sql` — the previous live body, byte for byte.
- `migrations/archive/README.md` — row for the archived `build_daily_session_dt_agreed.sql`.
- `tests/test_surface_pool_cap_sql.py` — 15 structural and parser tests.

**Verification:** `pytest tests/test_surface_pool_cap_sql.py`; then the header's VERIFY BEFORE / AFTER queries.

---

## TASK-1300: Run the pool cap against real data

**Status:** [x] Done (2026-12-01)
**Feature:** planner-surface-fixes
**Type:** test
**Complexity:** S (1-3h)
**Depends On:** TASK-1299

**Description:**
The management host is blocked by this sandbox's proxy, so the full function could not be dry-run from a file. A
read-only harness built from the migration's own SQL (temp tables, aborts with an exception, no `DROP` or
`TRUNCATE`) compared the old and new budgeting on the owner's real week. The first attempt contained `DROP` and
`TRUNCATE` and paused on the SQL tool's confirmation prompt; the DROP-free version ran.

**Acceptance Criteria:**
- [x] Owner's week with the seed minutes: old and new agree (3 listening tests), because neither plan picks a surface; the pool is flashcards 1, dual translation 173.
- [x] Owner's week with the measured minutes as a what-if (flashcards 0.7, translation 1.5): the old logic requests 17 flashcard blocks against a pool of 1 and loses 11.2 of 11.9 reserved minutes; the new logic plans 1 block, all 5 translations and 1 test (13.2 minutes) and loses nothing.
- [x] Nothing was written: temp tables only, aborted by `RAISE EXCEPTION`.

**Technical Notes:** the harness is generated from the migration text (not in the repo). Spacing cost is omitted; it only affects a skill's first slot.

**Files to Create / Modify:** none.

**Verification:** the harness printed `OLD_requested`, `NEW_requested`, `surface_pool` and the minutes lost.

---

## TASK-1301: Prepare measured time estimates (test account excluded)

**Status:** [x] Done (2026-12-01; prepared in the repo, then applied under TASK-1303)
**Feature:** planner-surface-fixes
**Type:** infra
**Complexity:** L (1-2d)
**Depends On:** none

**Description:**
`services/time_estimates.py` (quantile, clamps, exclusion; no blend), `scripts/audit_time_estimates.py` (read-only
report), `migrations/measured_time_estimates.sql` (applied 2026-12-01 under TASK-1303) and `tests/test_time_estimates.py`. The test
account is excluded by id and by the `@testing-linguadojo.com` domain everywhere, including a patched copy of the
existing nightly `refresh_practice_time_estimates`, which has no exclusion today.

**Acceptance Criteria:**
- [x] 500 scripted test-account rows change no estimate; a lookalike domain is not excluded.
- [x] Every aggregation in the draft carries the exclusion predicate; the patched nightly body differs from the old by exactly two predicates.
- [x] SQL seeds, units, caps, defaults and clamps equal the Python constants.
- [x] No live module imports the estimator (a test pins it).

**Technical Notes:** see [[decisions/ADR-075-measured-time-estimates]].

**Files to Create / Modify:**
- `services/time_estimates.py`, `scripts/audit_time_estimates.py`, `migrations/measured_time_estimates.sql`, `tests/test_time_estimates.py`

**Verification:** `pytest tests/test_time_estimates.py` (36 passed); `python scripts/audit_time_estimates.py`.

---

## TASK-1302: Decide ADR-075 (measured minutes)

**Status:** [x] Done (2026-12-01)
**Feature:** planner-surface-fixes
**Type:** docs
**Complexity:** XS (<1h)
**Depends On:** none (TASK-1298 and TASK-1299 are done)

**Description:**
Owner decisions: minimum 8 samples; tests left alone; weekly counts left alone; flashcards split into 10-card blocks
spread between the tests. Then, on the wiring: use the measured value as it is (no blend with the seed), spread the
blocks evenly over every gap, and never put one between a pre-study block and its test.

**Acceptance Criteria:**
- [x] ADR-075 is `accepted`, with the four decisions and the open points recorded.

**Technical Notes:** see [[decisions/ADR-075-measured-time-estimates]].

**Files to Create / Modify:**
- `wiki/decisions/ADR-075-measured-time-estimates.md` — status and decisions.

**Verification:** the ADR's status line.

---

## TASK-1303: Wire measured minutes and 10-card flashcard blocks into the planner

**Status:** [x] Done (2026-12-01; owner: "apply the wiring"). The Python still has to be deployed by the owner.
**Feature:** planner-surface-fixes
**Type:** feature
**Complexity:** L (1-2d)
**Depends On:** TASK-1302

**Description:**
The Python mirror reads `surface_time_estimates` for the two surfaces (`_measured_surface_minutes`, cached, a missing
table falls back to the seed); the nightly job `measured_time_estimates_refresh` (04:07 UTC); the queue emits 10-card
blocks and `_interleave_flashcards` divides them evenly over every gap (start, after each test, end), with pre-study
inserted directly before its test afterwards; the flashcards seed is 4.7 min (10 cards); the estimate is the measured
p75 itself (no blend), minimum 8 samples. Applied to the live database: `migrations/measured_time_estimates.sql`
(tables, exclusion, refresh, the patched nightly refresh and `test_time_estimate(text)`, each behind a drift guard)
and `migrations/flashcard_block_size_10_build_daily_session.sql` (as a guarded in-place edit).

**Acceptance Criteria:**
- [x] The Python mirror and the SQL read measured minutes in the same order (P50, measured, seed); tests pin it.
- [x] The test account changes no estimate (id and email domain), including in the patched nightly refresh.
- [x] Interleave: nothing dropped or reordered, deterministic; blocks divided evenly over all T + 1 gaps; nothing ever sits between a pre-study block and its test (pinned across the whole queue builder).
- [x] Real-data preview on the owner's account (read-only): 1 flashcard block (6 cards due) and 3 translations, no tests.
- [x] Applied and verified by hash: `test_time_estimate(text)` `b6871321…`, nightly refresh `26a92cc4…`, `build_daily_session` `add7bdbe…` (LF-normalised); RLS on both new tables; every function `service_role` only; the test account excluded and the owner counted.
- [x] `refresh_measured_time_estimates()` run once: flashcards 0.33 min per block (52 reviews, 50 test-account rows excluded), translation 1.54 min per passage (8 samples, 12 excluded). The first run failed on a missing `::numeric` cast before writing anything; fixed, re-applied, pinned by a test.
- [x] A live `build_daily_session` call for the TEST ACCOUNT: `surface_pool {flashcards 4, dual_translation 174}`, `surface_counts {flashcards 4, dual_translation 3}`.
- [ ] Owner deploys the Python (until then the old queue builder splits in 15s and the planner mirror reads the seed; this only under-serves a few cards).
- [ ] Decide the translation estimate: 1.54 min rests on exactly 8 samples from one account.

**Technical Notes:** rollback is the block-size rollback file, then `DROP` the new objects and re-run `migrations/archive/phase13_refresh_practice_time_estimates.sql` and the task715 `test_time_estimate`, as listed in the file headers. `surface_pool_cap_build_daily_session.sql` and `phase13_refresh_practice_time_estimates.sql` were archived (single-object files now superseded; the security lint's stale allowlist entry was removed with the second).

**Files to Create / Modify:**
- `services/study_session/queue.py`, `services/study_plan_service.py`, `services/time_estimates.py`, `web/scheduler.py`, `config.py`, `static/js/session/players/flashcards.js` (comment)
- `migrations/measured_time_estimates.sql`, `migrations/flashcard_block_size_10_build_daily_session.sql` (+ rollback)
- `tests/test_flashcard_blocks_and_measured_minutes.py`, `tests/test_time_estimates.py`, `tests/test_plannable_surfaces.py`, `tests/test_platform_scheduler.py`, `tests/test_session_budget_settings.py`

**Verification:** `pytest tests/test_flashcard_blocks_and_measured_minutes.py tests/test_time_estimates.py`; `select * from surface_time_estimates`; the VERIFY AFTER queries in both migration headers.

---

## TASK-1304: Cap tests' weekly carry-over at the allocator's ceiling

**Status:** [x] Done (2026-12-01, repo; owner: "yes")
**Feature:** planner-surface-fixes
**Type:** bug
**Complexity:** S (1-3h)
**Depends On:** TASK-1298

**Description:**
Found while testing TASK-1298: tests snowballed the same way. With nothing completed for eight weeks the failing
account's template (reading 6, listening 6) produced reading 16 and listening 13, 2.7 and 2.2 times the template,
because the carry-over is added after the allocator's 1.5 x ceiling. `count_ceiling(template)` is now the one
definition of the ceiling, used by the allocator and by `_carry_over_tests`, which cannot lift a count past it.
The cap never lowers a count the allocator already chose.

**Acceptance Criteria:**
- [x] No skill exceeds `count_ceiling` of its (rescaled) template over eight idle weeks.
- [x] Tests still carry over, up to the ceiling (reading 6 + 3 = 9).
- [x] The old uncapped behaviour is shown to leave the ceiling, so the test is not vacuous.

**Technical Notes:** `services/study_plan_service.py::count_ceiling`, `_carry_over_tests(..., ceilings)`, `derive_weekly_plan`. As with TASK-1298, the stored current-week plan is unchanged; it corrects when next week is computed.

**Files to Create / Modify:**
- `services/study_plan_service.py`, `tests/test_surface_carry_over.py` (14 tests)

**Verification:** `pytest tests/test_surface_carry_over.py` (14 passed).

---

---

## TASK-1305: Decide what to do about the nightly `refresh_practice_time_estimates()` that cannot run

**Status:** [?] Awaiting the owner's decision (it would change the planner's test minutes, which the owner asked to leave alone)
**Feature:** planner-surface-fixes
**Type:** bug
**Complexity:** XS (<1h) once decided
**Depends On:** an owner decision on measured minutes for tests

**2026-12-23:** the job is repaired and live without the test half (`migrations/nightly_time_estimates_and_frame_bands.sql`), so exercise seconds and minutes per new word get measured and test minutes stay as they are. Still open here: whether test minutes should follow measured times. No test type has the 30 samples yet.

**Description:**
Found 2026-12-01 while applying TASK-1303. The statement that builds the test-type median computes
`percentile_cont(0.5) WITHIN GROUP (ORDER BY ta.duration_ms) / 60000.0` (double precision) and passes it to
`ROUND(..., 1)`; `round(double precision, integer)` does not exist, so the function fails on its second statement and
rolls back, and nothing it computes is stored. Reproduced with a read-only SELECT; none of the 11 `dim_test_types` or
26 `dim_exercise_types` rows has a stored median. The patched copy in `measured_time_estimates.sql` keeps the same
expression on purpose (so nothing changes without a decision). The fix is one cast: `ROUND(src.p50_minutes::numeric, 1)`.

**Acceptance Criteria:**
- [ ] Owner decides whether stored test medians (30 samples per type in 30 days, test account excluded) should drive test minutes.
- [ ] If yes: add the cast, re-apply behind the existing drift guard, run once, list which types gained a value and what the planner now budgets.
- [ ] If no: leave it, and say in ADR-075 that the job is deliberately inert.

**Technical Notes:** not run against the live database to prove the failure, because a working run would write to `dim_exercise_types` and `dim_test_types`. Related: [[decisions/ADR-075-measured-time-estimates]] (open points).

**Files to Create / Modify:**
- `migrations/measured_time_estimates.sql` — the cast, if approved.

**Verification:** `select public.refresh_practice_time_estimates()` returns counts instead of an error; `select count(*) from dim_test_types where expected_minutes_p50 is not null`.
