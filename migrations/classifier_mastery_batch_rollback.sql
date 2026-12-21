-- Rollback of classifier_mastery_batch.sql: the app falls back to per-answer calls.
DROP FUNCTION IF EXISTS public.update_classifier_mastery_batch(uuid, jsonb);
