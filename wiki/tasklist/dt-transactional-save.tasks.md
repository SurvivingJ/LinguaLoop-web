---
title: "DT transactional save (ADR-061) — Follow-up Tasks"
feature: dt-transactional-save
prose_page: ../decisions/ADR-061-one-transactional-write-per-dt-submission.md
tech_page: ../features/dual-translation.tech.md
total_tasks: 3
done: 0
last_updated: 2026-12-18
---

# DT transactional save (ADR-061) — Follow-up Tasks

The build itself is TASK-1206 in [[tasklist/review-2026-11-22.tasks]] (done in the repository 2026-12-18). These three
tasks are what remains: applying the migration (needs the owner), deleting the old write path, and one open design question.

---

## TASK-1333: Apply `dt_transactional_save.sql` to the live database

**Status:** [?] Blocked — owner go-ahead (changes the live database)
**Feature:** dt-transactional-save
**Type:** infra
**Complexity:** XS (<1h)
**Depends On:** TASK-1206

**Description:**
Create `dt_json_insert`, `dt_save_graded_submission` and `dt_save_repair_session` on the live project. They are new functions and change no existing object or row. Until they exist the Python uses the old path (it logs one warning per function, once per 10 minutes, "is not deployed"). Either deploy order works.

**Acceptance Criteria:**
- [ ] The owner approves the apply
- [ ] The three functions exist, `SECURITY INVOKER`, `search_path = public, pg_temp`, executable by `service_role` only (`tests/sql/check_function_acls.sql` returns no rows)
- [ ] One real submission after the deploy is written through `dt_save_graded_submission` (no "is not deployed" warning; the submission has its reproduction, error rows and one grade)
- [ ] `NOTIFY pgrst, 'reload schema'` took effect (the RPC is callable without a PostgREST restart)

**Technical Notes:**
Apply with `apply_migration` without the file's BEGIN/COMMIT (the tool wraps its own transaction), as for the November and December migrations. Rollback: `migrations/dt_transactional_save_rollback.sql`. The functions are tested only on a throwaway Postgres 16 with minimal copies of the five tables; compare the real column lists first (`dt_error_instance` has optional asset columns that the dynamic insert intersects with the real columns).

**Files to Create / Modify:**
- `migrations/dt_transactional_save.sql` (header: mark APPLIED with the date)

**Verification:**
The migration's VERIFY AFTER query; then one submission through the app and a read of its rows.

---

## TASK-1334: Delete the statement-by-statement write path

**Status:** [ ] Not Started
**Feature:** dt-transactional-save
**Type:** refactor
**Complexity:** M (3-8h)
**Depends On:** TASK-1333

**Description:**
After the functions have been live for about two weeks with no "is not deployed" warnings and no loser-path log lines you cannot explain, delete what the functions replaced: the fallback body of `_persist_grade`, `_discard_error_rows`, the unique-violation branch in `submit()`, the legacy half of `repair.service.start_session`, and the item-less-session rebuild (`hooks._recreate_items`, `for_cached` healing). Make the functions mandatory (a missing function is then a 500, not a silent old path). Keep `_SubmissionLock` unless TASK-1335 decides otherwise.

**Acceptance Criteria:**
- [ ] No code path writes `dt_error_instance`, `dt_grade`, `dt_repair_session` or `dt_repair_item` for a submission except through the two functions
- [ ] `tests/test_dt_submit_concurrency.py` and the fallback cases in `tests/test_dt_atomic_save.py` are replaced by tests of the function path only
- [ ] `DT_TRANSACTIONAL_SAVE` is removed
- [ ] `wiki/features/dual-translation.tech.md` "Submit flow" lists no fallback

**Technical Notes:**
Do not start before TASK-1333 is live and observed. `tests/conftest.py` pins `DT_TRANSACTIONAL_SAVE=off` for older tests; those tests then need a fake RPC like `RpcStore` in `tests/test_dt_atomic_save.py`.

**Files to Create / Modify:**
- `routes/dual_translation.py`, `services/dual_translation/atomic_save.py`, `services/dual_translation/repair/service.py`, `services/dual_translation/repair/hooks.py`
- `tests/`

**Verification:**
`ruff check .` and `python -m pytest -q`; grep for `_discard_error_rows` returns nothing.

---

## TASK-1335: Decide: take the submission lock before grading?

**Status:** [?] Blocked — owner decision
**Feature:** dt-transactional-save
**Type:** feature
**Complexity:** M (3-8h)
**Depends On:** TASK-1333

**Question for the owner:** A double submit that lands on the other server process still pays the grader twice, because the database lock is taken after grading. Taking it before grading (or writing a "grading in progress" mark) avoids that, but holds a database connection for the length of a model call (several seconds) or needs a new column or table and cleanup of marks left by a crashed request. Is the saving worth it?

**Description:**
Measure first: count `dt_grading_call` rows in the last 30 days grouped by `submission_id` with more than one grading call in the same minute. If this almost never happens, record "won't do" with the number.

**Acceptance Criteria:**
- [ ] The measured count is recorded here
- [ ] The owner decides; if yes, a design (advisory lock with a session connection, or an in-progress mark with expiry) is written into ADR-061 before building

**Technical Notes:**
The in-process `_SubmissionLock` already stops the common double click inside one process (`Procfile`: 2 workers, 8 threads). Only the cross-worker duplicate is open.

**Files to Create / Modify:**
- `wiki/decisions/ADR-061-one-transactional-write-per-dt-submission.md`

**Verification:**
The count query result is in this task.

---
