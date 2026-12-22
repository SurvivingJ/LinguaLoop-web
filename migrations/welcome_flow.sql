-- =============================================================================
-- welcome_flow.sql  (TASK-1361, welcome flow; ADR-087)
-- =============================================================================
-- Purpose: remember the exam level a learner states in the welcome steps, and the
-- frequency band a placement opened at (wiki/features/welcome-flow.tech.md).
--
-- user_study_plans.stated_level
--   Text code of the learner's own answer (hsk1..hsk7, n5..n1, a1..c2, new, unsure).
--   NULL = never asked. Validated by services/welcome.py; never an exam result.
-- calibration_sessions.start_band
--   1..7 (7 = commonest words). The placement asks its opening words outwards from
--   this band. Stored so that every answer and a resume rebuild the same order.
--   NULL = the commonest-first order (no stated level, and every earlier session).
--
-- Grants: none. RLS and privileges of both tables are unchanged; the service role
-- writes both columns (ADR-034).
-- Locking: nullable columns with no default (catalog-only, no rewrite). The CHECK is
-- added NOT VALID, then validated under SHARE UPDATE EXCLUSIVE.
-- Idempotent and re-runnable. DDL only; no row is touched.
--
-- REQUIRES USER APPROVAL TO APPLY LIVE. Apply BEFORE deploying the code: the
-- placement and the welcome save write these columns.
--
-- Read-only check before apply (expect 0 rows):
--   SELECT table_name, column_name FROM information_schema.columns
--    WHERE table_schema = 'public'
--      AND (table_name, column_name) IN (('user_study_plans', 'stated_level'),
--                                        ('calibration_sessions', 'start_band'));
-- Read-only checks after apply:
--   SELECT table_name, column_name, data_type, is_nullable
--     FROM information_schema.columns
--    WHERE table_schema = 'public'
--      AND (table_name, column_name) IN (('user_study_plans', 'stated_level'),
--                                        ('calibration_sessions', 'start_band'));
--     -- expect 2 rows: smallint YES, text YES
--   SELECT convalidated FROM pg_constraint WHERE conname = 'calibration_sessions_start_band_chk';
--     -- expect t
--   SELECT (SELECT count(*) FROM public.user_study_plans WHERE stated_level IS NOT NULL),
--          (SELECT count(*) FROM public.calibration_sessions WHERE start_band IS NOT NULL);
--     -- expect 0, 0 until the new code is live
--
-- Undo (roll the code back first; the stated levels are lost):
--   ALTER TABLE public.calibration_sessions DROP COLUMN IF EXISTS start_band;
--   ALTER TABLE public.user_study_plans DROP COLUMN IF EXISTS stated_level;
--   NOTIFY pgrst, 'reload schema';
-- =============================================================================

BEGIN;

ALTER TABLE public.user_study_plans
  ADD COLUMN IF NOT EXISTS stated_level text NULL;

ALTER TABLE public.calibration_sessions
  ADD COLUMN IF NOT EXISTS start_band smallint NULL;

ALTER TABLE public.calibration_sessions DROP CONSTRAINT IF EXISTS calibration_sessions_start_band_chk;
ALTER TABLE public.calibration_sessions ADD CONSTRAINT calibration_sessions_start_band_chk
  CHECK (start_band BETWEEN 1 AND 7) NOT VALID;

COMMENT ON COLUMN public.user_study_plans.stated_level IS
  'Exam level the learner stated in the welcome steps (their own answer, not a result). NULL = never asked.';
COMMENT ON COLUMN public.calibration_sessions.start_band IS
  'Placement only: the zipf band the opening words start from (ADR-087). NULL = commonest first.';

COMMIT;

ALTER TABLE public.calibration_sessions VALIDATE CONSTRAINT calibration_sessions_start_band_chk;

NOTIFY pgrst, 'reload schema';
