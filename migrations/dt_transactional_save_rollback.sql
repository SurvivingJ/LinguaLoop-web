-- Rollback of dt_transactional_save.sql (ADR-061). No table or row is touched. The Python has no
-- other way to write a graded submission or a repair session: run this only together with
-- reverting the code that calls these functions, or every submit fails until they exist again.
BEGIN;
DROP FUNCTION IF EXISTS public.dt_save_repair_session(jsonb, jsonb);
DROP FUNCTION IF EXISTS public.dt_save_graded_submission(bigint, text, text, jsonb, jsonb, smallint, jsonb, jsonb);
DROP FUNCTION IF EXISTS public.dt_json_insert(text, jsonb, jsonb);
NOTIFY pgrst, 'reload schema';
COMMIT;
