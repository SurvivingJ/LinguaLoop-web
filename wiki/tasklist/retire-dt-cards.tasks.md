---
title: "Retire the DT error cards (ADR-062) — Follow-up Tasks"
feature: retire-dt-cards
prose_page: ../decisions/ADR-062-retire-dt-card-and-select-next-window-in-sql.md
tech_page: ../features/dual-translation-remediation.tech.md
total_tasks: 2
done: 0
last_updated: 2026-12-18
---

# Retire the DT error cards (ADR-062) — Follow-up Tasks

Part 1 of ADR-062 (retire the `dt_card` review cards) is TASK-1207 in [[tasklist/review-2026-11-22.tasks]], done in the
repository 2026-12-18. These two tasks are what remains. Both wait for the owner: one changes the live database, the other
was parked ("leave parked for now").

---

## TASK-1358: Export and drop the unused `dt_card` and `dt_card_review` tables

**Status:** [?] Blocked — owner go-ahead (drops live tables)
**Feature:** retire-dt-cards
**Type:** infra
**Complexity:** S (1-3h)
**Depends On:** TASK-1207

**Description:**
Since 2026-12-18 no code reads or writes `dt_card` (4 rows) or `dt_card_review` (0 rows). Export the rows to a file outside the repository (`data/backups/` is git-ignored; learner rows are never committed), drop both tables in one migration with a rollback that recreates them from `migrations/dt_cards.sql`, and remove the code that still names them. The one-off `data_fix_dt_cards_cross_language_20261123.sql` (deletes cards 11 and 12; listed in `migrations/archive/PENDING-2026-11-23.md`) becomes moot and is archived instead of applied. **Nothing here is run without the owner's go-ahead**; the script and the migration are written with a dry-run default.

**Acceptance Criteria:**
- [ ] The owner approves the drop
- [ ] The 4 cards are exported to a file in `data/backups/` before the drop (row count checked)
- [ ] The migration drops `dt_card_review` then `dt_card`; the rollback recreates both with their indexes, CHECKs, RLS and grants
- [ ] `credit_study_time` still accepts old `dt_card_review` ledger rows (the ledger keeps the value; only the tables go)
- [ ] `scripts/reset_test_user.py` no longer lists `dt_card`; `scripts/dt_rewrite_history_v6.py` and `tests/test_dt_rewrite_history_v6.py` keep working or are updated together (they build the tables from `migrations/dt_cards.sql`)
- [ ] `tests/test_migration_security_lint.py`'s list and `migrations/README` are updated (the original `dt_cards.sql` is archived with a README row)

**Technical Notes:**
Foreign keys: `dt_card` points at `dt_error_profile_entry`, `dt_error_instance` and `users`; `dt_card_review` points at `dt_card`. Nothing points at them, so no cascade is needed. `dt_error_profile_entry` stays (the `/profile` page reads it). Also decide whether to stop the nightly synthesis promoting entries to `queued` / `drilling` (they now lead nowhere); that is a separate, small change.

**Files to Create / Modify:**
- `migrations/drop_dt_card_tables.sql` and `_rollback.sql` (new, not applied), `scripts/export_dt_cards.py` (new, dry-run default)
- `scripts/reset_test_user.py`, `scripts/dt_rewrite_history_v6.py`, `tests/test_dt_rewrite_history_v6.py`, `tests/test_migration_security_lint.py`

**Verification:**
Dry run prints the 4 rows it would export and the objects it would drop; after the apply, `select to_regclass('public.dt_card')` is null and `/dual-translation` and a practice session still load.

---

## TASK-1359: ADR-062 part 2: choose the `/next` window in SQL

**Status:** [?] Parked — owner, 2026-12-18: "Leave parked for now"
**Feature:** retire-dt-cards
**Type:** refactor
**Complexity:** L (1-2d)
**Depends On:** none

**Description:**
`dt_next_inputs` returns the sentence rows of every candidate test (about 176 KB for zh, measured 2026-11-23) although `GET /next` uses only the first eligible window. Part 2 would make the RPC return only the chosen window (or the first K candidates). (The per-table fallback that duplicated the RPC path was deleted 2026-12-22.) Risky (the serving order and the sentence-reference review rules must be reproduced exactly in SQL) and the gain is unmeasured, so it stays parked. When picked up it ships as one path: no environment switch between the old and the new selection.

**Acceptance Criteria:**
- [ ] The owner un-parks it
- [ ] Before/after: `length(dt_next_inputs(...)::text)` for a zh learner and `/next` latency, both measured and written down
- [ ] The serving order (resume, new window from an attempted test, new window from an untaken test nearest the learner's level, skipped, re-serve) is unchanged, with SQL tests on a throwaway Postgres
- [x] The per-table fallback and its 10-minute retry window are deleted (done on its own, 2026-12-22)

**Technical Notes:**
See [[decisions/ADR-062-retire-dt-card-and-select-next-window-in-sql]] (decision 2) and [[features/dual-translation.tech]] ("Reads (TASK-990)"). The hash-based rotation key computed in Python would need `pgcrypto` or an equivalent stable SQL order.

**Files to Create / Modify:**
- `migrations/dt_next_inputs.sql` (changed), `routes/dual_translation.py` (`_choose_next`, `_NextInputs`), `tests/test_dt_next_inputs.py`, a new SQL test

**Verification:**
Measure the payload and time `/next` for a zh learner; run the serving-order tests.

---
