-- Rollback for prestudy_self_report_known.sql (ADR-078).
-- Words already raised to 0.90 by a self-report keep their p_known and status:
-- the estimate is not undone, only the evidence-kind bookkeeping is removed.
DROP FUNCTION IF EXISTS public.update_vocabulary_from_self_report_batch(uuid, smallint, jsonb);
ALTER TABLE public.prestudy_sessions DROP COLUMN IF EXISTS marked_known_senses;
ALTER TABLE public.user_vocabulary_knowledge DROP COLUMN IF EXISTS self_report_known;
