---
title: "DT transactional save (ADR-061) — Follow-up Tasks"
feature: dt-transactional-save
prose_page: ../decisions/ADR-061-one-transactional-write-per-dt-submission.md
tech_page: ../features/dual-translation.tech.md
total_tasks: 3
done: 2
last_updated: 2026-12-19
---

# DT transactional save (ADR-061) — Follow-up Tasks

The build itself is TASK-1206 in [[tasklist/review-2026-11-22.tasks]] (done in the repository 2026-12-18). These three
tasks are what remains: applying the migration (needs the owner), deleting the old write path, and one open design question.

---

## TASK-1353: Apply `dt_transactional_save.sql` to the live database

**Status:** [x] Done 2026-12-19 — applied with the owner's go-ahead ("Yes, apply the migration"); the first real submission after the deploy is still to be read back (below)
**Feature:** dt-transactional-save
**Type:** infra
**Complexity:** XS (<1h)
**Depends On:** TASK-1206

**Description:**
Create `dt_json_insert`, `dt_save_graded_submission` and `dt_save_repair_session` on the live project. They are new functions and change no existing object or row, so applying them first is safe for the code that is live now. **Apply them before deploying PR #84: the new code has no other way to write a graded submission, and without the functions every submit fails with an error that names this migration.**

**Acceptance Criteria:**
- [x] The owner approves the apply
- [x] The three functions exist, `SECURITY INVOKER`, `search_path = public, pg_temp`, ACL `{postgres=X/postgres,service_role=X/postgres}` (read from `pg_proc`; `tests/sql/check_function_acls.sql` itself not run)
- [ ] One real submission after the deploy is written through `dt_save_graded_submission` (the submission has its reproduction, error rows and one grade)
- [x] A rolled-back smoke test on the live project: two attempts on one passage by one user both saved (two submissions, two grades, the error row kept), a repeat save of the first refused and its reproduction untouched; no test row left behind
- [ ] `NOTIFY pgrst, 'reload schema'` took effect (the RPC is callable without a PostgREST restart): only visible from the app

**Technical Notes:**
Apply with `apply_migration` without the file's BEGIN/COMMIT (the tool wraps its own transaction), as for the November and December migrations. Rollback: `migrations/dt_transactional_save_rollback.sql`. The functions are tested only on a throwaway Postgres 16 with minimal copies of the five tables; compare the real column lists first (`dt_error_instance` has optional asset columns that the dynamic insert intersects with the real columns).

**Files to Create / Modify:**
- `migrations/dt_transactional_save.sql` (header: mark APPLIED with the date)

**Verification:**
The migration's VERIFY AFTER query; then one submission through the app and a read of its rows.

---

## TASK-1354: Delete the statement-by-statement write path

**Status:** [x] Done 2026-12-18 (repo), as part of ADR-061's build (owner, same day: code changes are live, no environment variable switches between new and old code)
**Feature:** dt-transactional-save
**Type:** refactor
**Complexity:** M (3-8h)
**Depends On:** TASK-1206

**Description:**
There is one write path. `_persist_grade` and `repair.service.start_session` only call the two functions through `atomic_save`; `_discard_error_rows`, the unique-violation retry, the per-table insert with asset-column retry, `repair.store.insert_session` / `insert_items` and the `DT_TRANSACTIONAL_SAVE` switch are deleted. `_SubmissionLock` stays (cost guard, TASK-1355) and so does `hooks._recreate_items` (it heals sessions stored before ADR-061 without items, through the same function).

**Acceptance Criteria:**
- [x] No code path writes `dt_error_instance`, `dt_grade`, `dt_repair_session` or `dt_repair_item` for a submission except through the two functions
- [x] Older route tests run on a double of the function (`tests/_dt_save_fakes.py`, installed by `tests/conftest.py`); `tests/test_dt_atomic_save.py` tests the real client
- [x] `DT_TRANSACTIONAL_SAVE` does not exist
- [x] `wiki/features/dual-translation.tech.md` "Submit flow" lists no fallback

**Technical Notes:**
The grading-asset columns are no longer retried without when missing: the SQL function writes only the columns the table has. The read side's retry without those columns (`_asset_columns_usable`) was removed 2026-12-22. The `dt_grading_call` write is still best-effort.

**Files to Create / Modify:**
- `routes/dual_translation.py`, `services/dual_translation/atomic_save.py`, `services/dual_translation/repair/service.py`, `services/dual_translation/repair/store.py`
- `tests/`

**Verification:**
`ruff check .` and `python -m pytest -q`; grep for `_discard_error_rows` and `DT_TRANSACTIONAL_SAVE` returns nothing in code.

---

## TASK-1355: Decide: take the submission lock before grading?

**Status:** [?] Blocked — owner decision
**Feature:** dt-transactional-save
**Type:** feature
**Complexity:** M (3-8h)
**Depends On:** TASK-1353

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
