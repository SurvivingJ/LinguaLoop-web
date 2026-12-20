-- =============================================================================
-- db_review_exercise_history_view.sql — database design review (Dec 2026), fix 8.
-- Date: 2026-12-21
--
-- user_exercise_history was a trigger copy of exercise_attempts (rows with an
-- exercise_id), adding only the exercise's language and the UTC date. Checked on
-- 2026-12-21: all 778 history rows equal the attempts-derived rows below, both ways
-- (EXCEPT ALL is empty). The copy becomes a view with the same name and columns, so
-- get_practice_session, irt_compute_user_theta and services/irt/calibrator.py read it
-- unchanged, and each answer stops writing a second row.
--   * id is now the attempt's uuid (only calibrator.py orders by it, for paging).
--   * Anti-repeat lookups use idx_ea_user_exercise (user_id, exercise_id).
--   * security_invoker: callers see exactly what exercise_attempts' RLS allows them.
-- STATUS: APPLIED to the live project 2026-12-21 (owner approved in Supabase). Checked after: view returns the same 778 rows; get_practice_session and irt_compute_user_theta run.
-- Rollback: db_review_exercise_history_view_rollback.sql (rebuilds the table from attempts).
-- =============================================================================

BEGIN;

DROP TRIGGER IF EXISTS trigger_sync_exercise_history ON public.exercise_attempts;
DROP TABLE public.user_exercise_history;
DROP FUNCTION IF EXISTS public.sync_exercise_history();

CREATE VIEW public.user_exercise_history WITH (security_invoker = true) AS
SELECT a.id,
       a.user_id,
       e.language_id::smallint                        AS language_id,
       a.exercise_id,
       a.sense_id,
       a.exercise_type,
       a.is_correct,
       COALESCE(a.is_first_attempt, true)             AS is_first_attempt,
       (a.created_at AT TIME ZONE 'UTC')::date         AS session_date,
       a.created_at
  FROM public.exercise_attempts a
  JOIN public.exercises e ON e.id = a.exercise_id;

REVOKE ALL ON public.user_exercise_history FROM anon, authenticated;
GRANT SELECT ON public.user_exercise_history TO authenticated, service_role;

COMMIT;
