---
title: "ADR-061: One transactional write per Dual Translation submission"
status: accepted
date: 2026-11-23
---

# ADR-061: One transactional write per Dual Translation submission

**Accepted 2026-12-18** (owner: "Yes" to building it). Built in the repository the same day; the migration `migrations/dt_transactional_save.sql` is **not applied** to the live database and waits for the owner's go-ahead (TASK-1353). The section "Decision (proposed)" below is the original proposal; "Amendment: as built" says where the build differs from it.

## Context

A graded Dual Translation (DT) submission is saved by several separate statements with no transaction
([[features/dual-translation.tech]], "Submit flow and duplicate submits"):

1. update `dt_submission` (the reproduction);
2. insert the `dt_error_instance` rows;
3. insert `dt_grade` (UNIQUE `submission_id`), deliberately **last** so that a failed error insert leaves no grade and the retry re-grades (ADR-019, TASK-633);
4. insert the `dt_grading_call` rows (best-effort);
5. create the repair session (`dt_repair_session`, UNIQUE `submission_id`), then insert its items (`dt_repair_item`) in a second statement.

Correctness therefore depends on statement order, on the browser's double-click guard and, since 2026-11-23, on two pieces of application code:

- a per-submission lock held **inside one process** (`_SubmissionLock`, 90 s wait);
- cleanup-on-conflict: when the `dt_grade` insert loses a race, the loser deletes only the error rows it inserted (`_discard_error_rows`) and returns the stored grade.

Known gaps that remain:

- `Procfile` runs `gunicorn ... --workers 2 --worker-class gthread --threads 8`. A double submit that lands on the other worker is not covered by the in-process lock: both grade, and the grader (a paid or rate-limited model call) is paid twice. The loser's rows are cleaned up afterwards.
- A failed items insert leaves a repair session with no items. This needs self-healing: the next cached submit rebuilds the items (`hooks._recreate_items`, re-planned with the current planner under the old session's status), or serves the full grade.
- A losing duplicate submit overwrites `dt_submission.reproduction` and `idempotency_key` before its grade insert fails (pre-existing), leaving the row with the loser's text beside the winner's grade.
- `dt_repair_item` has no unique constraint (checked live 2026-11-23: primary key only), so two cached re-submits on a session with no items, on different workers, could insert the items twice.
- Failure modes are handled in several places (persist order, the lock, the cleanup, the rebuild), each with its own tests; a new write added later has to remember all of them.

## Decision (proposed)

Write a graded submission with **one SQL function** (a Postgres RPC, for example `dt_save_graded_submission`), called once by `submit()` after grading:

- it takes a **per-submission advisory lock** (`pg_advisory_xact_lock` on the submission id), so concurrent submits of the same submission serialise across all workers and hosts;
- inside that lock and one transaction it checks whether a `dt_grade` already exists and, if so, returns the stored grade (and its repair payload inputs) without writing;
- otherwise it writes the reproduction, the `dt_error_instance` rows, the `dt_grade`, the repair session and its items atomically, and returns what `_cached_grade` returns today;
- `dt_grading_call` rows may stay a separate best-effort write (they are an audit log, also written when no grade is saved).

Afterwards remove the in-process lock, `_discard_error_rows`, the loser-handling branch in `submit()` and the item-less-session rebuild, and keep the existing tests as characterisation tests of the function.

The grader call stays outside the transaction (it is slow); the second worker still waits at the lock **after** its own grading call, so a cross-worker duplicate still pays the grader twice unless the lock is taken (or a "grading in progress" mark is written) before grading. Whether to take it before grading (and hold a database connection for the length of a model call) or accept the duplicate cost is part of the owner's decision.

## Consequences

- Easier: a half-written submission cannot exist (no orphan error rows, no session without items); duplicate handling is one rule in one place and works across workers; the nightly synthesis, which reads `dt_error_instance` directly, cannot see rows of a grade that was not stored.
- Harder: a migration and an RPC with a large JSON argument to maintain in SQL, outside the Python test suite's reach unless a SQL test is added; the function has to reproduce the column handling of `_error_columns` (the optional asset columns and their 10-minute fallback), so the logic of "missing migration tolerance" moves or is dropped.
- Constrained: the grade-last ordering rule (ADR-019) becomes the transaction's job; any new table written per submission must be added to the function.

## Alternatives Considered

- **Keep as is** (in-process lock, cleanup-on-conflict, rebuild of item-less sessions). Cheapest, already written; leaves the cross-worker double grade and the possible duplicate items, and keeps the failure handling spread over several modules.
- **Unique constraints only** (for example a unique key on `dt_repair_item` by session and sentence, plus `ON CONFLICT DO NOTHING` inserts). Fixes the duplicate items but not orphan error rows or the double grading; the error rows would need their own key.
- **Single worker or sticky routing per submission.** Removes the cross-worker case without SQL, but constrains deployment and does not fix the partial-write cases.

## Amendment: as built (2026-12-18)

What was built, and where it differs from the proposal above.

1. **Two functions, not one.** `public.dt_save_graded_submission(...)` writes the reproduction, the `dt_error_instance` rows and the `dt_grade` in one transaction. `public.dt_save_repair_session(session, items)` writes the repair session and its items in a second transaction. They are separate because the repair plan is made from the stored error rows' ids, which exist only after the first function returns; folding the session into the first function would have moved the planner into SQL. Both are `SECURITY INVOKER`, `search_path = public, pg_temp`, `service_role` only. A helper `dt_json_insert(table, rows, fixed)` (whitelist: `dt_error_instance`, `dt_repair_session`, `dt_repair_item`) inserts the union of the rows' keys that are real columns, so PostgREST's bulk-insert behaviour (missing key = NULL, unknown key ignored) and the optional asset columns need no special code.
2. **Same lock, per submission, both functions** (`pg_advisory_xact_lock(hashtextextended('dt_save_graded_submission:' || id, 0))`; the session function uses its own key). The second concurrent call waits, then sees the stored grade (or session) and **writes nothing, not even its reproduction**. That closes the "a losing submit overwrites `dt_submission.reproduction`" gap. The first function returns `{"saved": false}`; `submit()` then serves the stored grade as a cached re-submit. The second function returns the existing session as it is and inserts items only while the session has none, which closes the duplicate-items gap without a unique constraint on `dt_repair_item`.
3. **The lock is taken after grading (the open question in the proposal).** The grader call stays outside the transaction and no database connection is held for a model call. A duplicate that lands on the other worker therefore still pays the grader twice; the database makes the result correct, not cheaper. Taking it before grading is TASK-1355 (owner decision).
4. **The in-process lock stays.** The proposal said to remove `_SubmissionLock`. It is kept as a cost guard: inside one process the second submit still waits for the first and finds the stored grade instead of paying the grader a second time. It is no longer needed for correctness.
5. **One path, no switch (owner, 2026-12-18: code changes are live, no environment variable switches between new and old code).** `routes/dual_translation.py` and `repair/service.py` call the functions through `services/dual_translation/atomic_save.py`, and there is no other way to write a graded submission or a repair session: the statement-by-statement write, `_discard_error_rows` and `repair.store.insert_session/insert_items` are deleted. A missing function fails the request with an error that names the migration (the grade is not stored; the learner's retry grades again), so **the migration must be applied before the code is deployed**; the functions are new, so applying them first changes nothing for the code that is live now. `hooks._recreate_items` stays: it heals sessions stored before this change without items, now through the same function.
6. **`dt_grading_call` rows stay a separate best-effort write**, as proposed.

**Tests.** `tests/test_dt_transactional_save_sql.py` runs the functions on a throwaway Postgres 16 (14 tests: rollback when an error insert or the grade insert fails, a second save changes nothing, two concurrent saves leave one set of rows, items inserted once, the helper refuses other tables, `service_role` only, rollback file drops them); with the advisory-lock lines removed both concurrency tests fail. `tests/test_dt_atomic_save.py` covers the Python side (a missing function names the migration, other errors raised as they are, the loser answered from the stored grade, the repair session through the real client). Older route tests run on a double of the function over their fake tables (`tests/_dt_save_fakes.py`). The two files replace the in-process-only concurrency tests as the evidence for the rule; `tests/test_dt_submit_concurrency.py` keeps the route-level cases (the loser is answered from the stored grade, a failed grade insert leaves nothing, a retry grades again).

**Apply order.** Migration first, then deploy. Rollback: revert the code, then run `migrations/dt_transactional_save_rollback.sql` (it drops the three functions; run alone it would make every submit fail).

## Related Pages
- [[features/dual-translation.tech]] — submit flow and the known limit
- [[tasklist/dt-transactional-save.tasks]] — apply the migration, lock before grading
- [[features/dt-guided-self-repair.tech]] — session and item inserts, known issues
- [[decisions/ADR-045-dt-guided-self-repair]]
- [[decisions/ADR-062-retire-dt-card-and-select-next-window-in-sql]] — the companion proposal
- [[database/schema.tech]]
