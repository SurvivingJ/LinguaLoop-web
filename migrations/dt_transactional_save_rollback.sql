-- Rollback of dt_transactional_save.sql (ADR-061). Safe at any time: the Python falls back to the
-- statement-by-statement write by itself when these functions are absent (PGRST202), after at most
-- ten minutes of remembering they were missing. No table or row is touched.
BEGIN;
DROP FUNCTION IF EXISTS public.dt_save_repair_session(jsonb, jsonb);
DROP FUNCTION IF EXISTS public.dt_save_graded_submission(bigint, text, text, jsonb, jsonb, smallint, jsonb, jsonb);
DROP FUNCTION IF EXISTS public.dt_json_insert(text, jsonb, jsonb);
NOTIFY pgrst, 'reload schema';
COMMIT;
