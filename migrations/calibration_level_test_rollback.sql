-- =============================================================================
-- calibration_level_test_rollback.sql  (TASK-1399) — reverses calibration_level_test.sql
-- =============================================================================
-- Refuses to run while level-test sessions exist, because the restored mode CHECK
-- would not hold. To discard them deliberately (their responses go by ON DELETE
-- CASCADE; the knowledge evidence they wrote stays):
--   DELETE FROM public.calibration_sessions WHERE mode = 'level';
-- Roll the app code back first. REQUIRES USER APPROVAL TO APPLY LIVE.
-- =============================================================================

BEGIN;

DO $$
BEGIN
  IF EXISTS (SELECT 1 FROM public.calibration_sessions WHERE mode = 'level') THEN
    RAISE EXCEPTION 'level-test sessions exist; delete them first (see the header of this file)';
  END IF;
END $$;

DROP FUNCTION IF EXISTS public.calibration_level_ledger(uuid, smallint, timestamptz);
DROP FUNCTION IF EXISTS public.calibration_level_missed(uuid, smallint, smallint, integer[], integer, integer);
DROP FUNCTION IF EXISTS public.calibration_level_summary(uuid, smallint, smallint, integer[], smallint[]);
DROP FUNCTION IF EXISTS public.calibration_level_answer(uuid, uuid, bigint, smallint, integer);
DROP FUNCTION IF EXISTS public.calibration_level_next(uuid, uuid, integer[], timestamptz);
DROP FUNCTION IF EXISTS public.calibration_level_skip(uuid, text, integer);
DROP FUNCTION IF EXISTS public.calibration_level_words(uuid, smallint, smallint, integer[], timestamptz);

DROP INDEX IF EXISTS public.uq_calibration_sessions_level;
ALTER TABLE public.calibration_sessions DROP CONSTRAINT IF EXISTS calibration_sessions_mode_chk;
ALTER TABLE public.calibration_sessions ADD CONSTRAINT calibration_sessions_mode_chk
  CHECK (mode IN ('definition', 'pronunciation', 'placement')) NOT VALID;

-- The placement's candidates as calibration_placement_rpcs.sql defines them.
CREATE OR REPLACE FUNCTION public.calibration_placement_candidates(
    p_user_id uuid, p_session_id uuid, p_word_language_id smallint,
    p_definition_language_id smallint, p_band smallint, p_exclude_days integer)
RETURNS TABLE (sense_id integer, vocab_id integer, lemma text, definition text,
               zipf real, zipf_band smallint)
LANGUAGE sql STABLE
SET search_path = public, pg_temp
AS $$
    SELECT p.sense_id, p.vocab_id, p.lemma, s.definition, p.zipf, p.zipf_band
      FROM calibration_anchor_pool p
      JOIN dim_word_senses s ON s.id = p.sense_id AND s.sense_rank = 1
     WHERE p.word_language_id = p_word_language_id
       AND p.definition_language_id = p_definition_language_id
       AND p.has_embedding
       AND (p_band IS NULL OR p.zipf_band = p_band)
       AND NOT EXISTS (SELECT 1 FROM calibration_anchor_blocklist b WHERE b.sense_id = p.sense_id)
       AND NOT EXISTS (SELECT 1 FROM calibration_responses r
                        WHERE r.session_id = p_session_id AND r.anchor_vocab_id = p.vocab_id)
       AND NOT EXISTS (SELECT 1 FROM calibration_responses r
                        WHERE r.user_id = p_user_id
                          AND r.anchor_vocab_id = p.vocab_id
                          AND r.answered_at IS NOT NULL
                          AND r.answered_at > now() - make_interval(days => greatest(coalesce(p_exclude_days, 180), 0)));
$$;

REVOKE ALL ON FUNCTION public.calibration_placement_candidates(uuid, uuid, smallint, smallint, smallint, integer) FROM PUBLIC, anon, authenticated;
GRANT EXECUTE ON FUNCTION public.calibration_placement_candidates(uuid, uuid, smallint, smallint, smallint, integer) TO service_role;

COMMIT;

ALTER TABLE public.calibration_sessions VALIDATE CONSTRAINT calibration_sessions_mode_chk;
