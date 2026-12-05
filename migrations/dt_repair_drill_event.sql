-- ============================================================================
-- Dual Translation — answer lock-in drill: allow the drill_finished event kind
-- Date: 2026-12-04
-- Spec: wiki/features/dt-guided-self-repair.tech.md (section 18.7; DDL at 9.1)
--
-- After the answer is shown in the repair sheet the learner can practise it
-- (copy it, fill random gaps, re-translate it). One dt_repair_event row per
-- drill records how it went, with kind = 'drill_finished'. The kind column has
-- a CHECK listing the allowed kinds, so the list is widened by one value:
--
--   before (dt_guided_self_repair.sql): step_opened, hint_shown, revision_checked,
--           answer_shown, disputed, kept, skipped, episode_closed
--   after:  the same eight + drill_finished
--
-- The constraint is the unnamed inline column CHECK of dt_guided_self_repair.sql,
-- so PostgreSQL named it <table>_<column>_check = dt_repair_event_kind_check.
-- It is dropped (IF EXISTS) and recreated with the same name.
--
-- Additive and idempotent: every existing row already satisfies the wider list,
-- and a second run drops and recreates the same constraint, so it is harmless.
-- No new table, no new column, no data change, no grant change (RLS and the
-- revoked client grants of dt_repair_event are untouched).
--
-- Lock window (migrations/CLAUDE.md): the new CHECK is added NOT VALID inside the
-- transaction (no table scan, only a brief ACCESS EXCLUSIVE lock) and validated
-- after COMMIT under the weaker SHARE UPDATE EXCLUSIVE lock. New rows are
-- enforced from the moment the constraint exists.
--
-- SEARCH-BEFORE-ARCHIVE (migrations/CLAUDE.md): dt_guided_self_repair.sql still
-- creates the three tables and the other CHECKs, so it stays the record of
-- those objects and is not archived; only its kind CHECK is widened here. A
-- fresh database must apply it first, then this file.
--
-- Rollback: dt_repair_drill_event_rollback.sql.
-- APPLIED to the live project on 2026-12-05 (owner: "Apply the migration"), through the
-- Supabase MCP as migration `dt_repair_drill_event` (version 20261205010917): the DROP and
-- the ADD ... NOT VALID in one apply_migration call, then VALIDATE CONSTRAINT as its own
-- statement. Before: the live constraint was dt_repair_event_kind_check, validated, eight
-- kinds; 116 rows, none drill_finished. After: nine kinds, validated, the same 116 rows.
--
-- VERIFY after applying:
--   SELECT pg_get_constraintdef(oid) FROM pg_constraint
--    WHERE conrelid = 'public.dt_repair_event'::regclass
--      AND conname = 'dt_repair_event_kind_check';        -- lists nine kinds
--   SELECT convalidated FROM pg_constraint
--    WHERE conname = 'dt_repair_event_kind_check';        -- t
-- ============================================================================

BEGIN;

ALTER TABLE public.dt_repair_event
    DROP CONSTRAINT IF EXISTS dt_repair_event_kind_check;

ALTER TABLE public.dt_repair_event
    ADD CONSTRAINT dt_repair_event_kind_check
    CHECK (kind IN ('step_opened','hint_shown','revision_checked','answer_shown',
                    'disputed','kept','skipped','episode_closed','drill_finished'))
    NOT VALID;

COMMIT;

ALTER TABLE public.dt_repair_event
    VALIDATE CONSTRAINT dt_repair_event_kind_check;
