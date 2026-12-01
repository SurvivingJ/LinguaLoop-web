---
title: "Planner: flashcards and translation reach the daily queue — Task Breakdown"
feature: planner-surface-fixes
prose_page: ../pages/study-session.md
tech_page: ../features/study-plans.tech.md
total_tasks: 7
done: 6
last_updated: 2026-12-01
---

# Planner: flashcards and translation reach the daily queue — Task Breakdown

TASK-1298 to TASK-1304. Background: on 2026-12-01 the owner asked why flashcards never reached the daily
queue (log entry "Do flashcards make it into the daily queue?"). Findings: a surface the planner never reached
kept growing through the weekly carry-over (flashcards 7 -> 21 blocks a week against a 105-minute week); the
daily pass could request more blocks than the learner had cards for and the dropped blocks' minutes were lost;
and the planner budgets with seeds that are 10–14 times too high for these two surfaces. The owner chose
"do fixes 1–2, prep 3 but do not implement yet, and make sure it excludes the test account".
Decision for the third: [[decisions/ADR-072-measured-time-estimates]] (proposed).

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
learner whose week plans it. Does not make a surface more likely to be chosen (ADR-072).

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

**Status:** [x] Done (2026-12-01, repo; nothing wired)
**Feature:** planner-surface-fixes
**Type:** infra
**Complexity:** L (1-2d)
**Depends On:** none

**Description:**
`services/time_estimates.py` (blend, quantile, clamps, exclusion), `scripts/audit_time_estimates.py` (read-only
report), `migrations/measured_time_estimates.sql` (NOT APPLIED) and `tests/test_time_estimates.py`. The test
account is excluded by id and by the `@testing-linguadojo.com` domain everywhere, including a patched copy of the
existing nightly `refresh_practice_time_estimates`, which has no exclusion today.

**Acceptance Criteria:**
- [x] 500 scripted test-account rows change no estimate; a lookalike domain is not excluded.
- [x] Every aggregation in the draft carries the exclusion predicate; the patched nightly body differs from the old by exactly two predicates.
- [x] SQL seeds, units, caps, defaults and clamps equal the Python constants.
- [x] No live module imports the estimator (a test pins it).

**Technical Notes:** see [[decisions/ADR-072-measured-time-estimates]].

**Files to Create / Modify:**
- `services/time_estimates.py`, `scripts/audit_time_estimates.py`, `migrations/measured_time_estimates.sql`, `tests/test_time_estimates.py`

**Verification:** `pytest tests/test_time_estimates.py` (36 passed); `python scripts/audit_time_estimates.py`.

---

## TASK-1302: Decide ADR-072 (measured minutes)

**Status:** [x] Done (2026-12-01)
**Feature:** planner-surface-fixes
**Type:** docs
**Complexity:** XS (<1h)
**Depends On:** none (TASK-1298 and TASK-1299 are done)

**Description:**
Owner decisions: minimum 8 samples; tests left alone; weekly counts left alone; flashcards split into 10-card blocks
spread between the tests. The blend's prior weight was not answered; 3 is in the code as a default.

**Acceptance Criteria:**
- [x] ADR-072 is `accepted`, with the four decisions and the open points recorded.

**Technical Notes:** see [[decisions/ADR-072-measured-time-estimates]].

**Files to Create / Modify:**
- `wiki/decisions/ADR-072-measured-time-estimates.md` — status and decisions.

**Verification:** the ADR's status line.

---

## TASK-1303: Wire measured minutes and 10-card flashcard blocks into the planner

**Status:** [~] In Progress — code and migrations written and tested; awaiting the owner's go-ahead to apply
**Feature:** planner-surface-fixes
**Type:** feature
**Complexity:** L (1-2d)
**Depends On:** TASK-1302

**Description:**
Done in the repo: the Python mirror reads `surface_time_estimates` for the two surfaces (`_measured_surface_minutes`,
cached, a missing table falls back to the seed); the nightly job `measured_time_estimates_refresh` (04:07 UTC); the
queue emits 10-card blocks and `_interleave_flashcards` spreads them (first leads, the rest after tests); the
flashcards seed is 4.7 min (10 cards); defaults are minimum 8 and prior weight 3. Written, not applied:
`migrations/measured_time_estimates.sql` (tables, exclusion, refresh, the patched nightly refresh and
`test_time_estimate(text)`, each behind a drift guard) and `migrations/flashcard_block_size_10_build_daily_session.sql`.

**Acceptance Criteria:**
- [x] The Python mirror and the SQL read measured minutes in the same order (P50, measured, seed); tests pin it.
- [x] The test account changes no estimate (id and email domain), including in the patched nightly refresh.
- [x] Interleave: nothing dropped or reordered, deterministic, prestudy still precedes each test.
- [x] Real-data preview on the owner's account (read-only): 1 flashcard block (6 cards due) and 3 translations, no tests.
- [ ] Apply `measured_time_estimates.sql`, run `refresh_measured_time_estimates()` once, apply the block-size migration, verify by hash, deploy the Python (owner go-ahead).
- [ ] Decide the translation seed (12 min crowds tests out of today's plan; 3 min does not).

**Technical Notes:** the migrations must be applied together with the Python deploy; a mismatch (pool counted in 15s while the queue serves 10s) only under-serves a few cards. Rollback: the block-size rollback file, then `DROP` the new objects and re-run `phase13_refresh_practice_time_estimates.sql` and the task715 `test_time_estimate` as listed in the file headers.

**Files to Create / Modify:**
- `services/study_session/queue.py`, `services/study_plan_service.py`, `services/time_estimates.py`, `web/scheduler.py`, `config.py`, `static/js/session/players/flashcards.js` (comment)
- `migrations/measured_time_estimates.sql`, `migrations/flashcard_block_size_10_build_daily_session.sql` (+ rollback)
- `tests/test_flashcard_blocks_and_measured_minutes.py`, `tests/test_time_estimates.py`, `tests/test_plannable_surfaces.py`, `tests/test_platform_scheduler.py`, `tests/test_session_budget_settings.py`

**Verification:** `pytest tests/test_flashcard_blocks_and_measured_minutes.py` (26); after applying, the VERIFY AFTER queries in both migration headers and a live session showing a Flashcards row in blocks of 10.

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
