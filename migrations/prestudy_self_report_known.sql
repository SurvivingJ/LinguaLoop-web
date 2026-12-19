-- =============================================================================
-- Prestudy: "I already know this word" (ADR-078)
-- =============================================================================
-- A learner can mark a word known on the prestudy page (preview, word list and
-- prime). That is a self-report, its own evidence kind (like placement, see
-- placement_evidence_kind.sql): it is NOT a word-test answer and never touches
-- word_test_correct / word_test_wrong, so it cannot make a word "rated known
-- after a direct check".
--
--   * user_vocabulary_knowledge.self_report_known: how many times the learner
--     said "I know this" for the sense (fast default: no table rewrite).
--   * update_vocabulary_from_self_report_batch(user, language, sense ids):
--     p_known = GREATEST(current p_known, 0.90) - a claim only raises the
--     estimate, never lowers it, and lands exactly on the 'known' band.
--     status becomes bkt_status(p_known); an explicit "known" supersedes an
--     earlier 'user_marked_unknown'. Senses outside p_language_id are ignored.
--     It writes the row and nothing else: no ladder admission, no flashcards,
--     no bkt_infer_from_frequency (the Python caller does not run side effects).
--   * prestudy_sessions.marked_known_senses: the words marked in that session,
--     so the evaluation can separate "already knew it" from "learned it".
--
-- Rollback: prestudy_self_report_known_rollback.sql. Applied to the live database
-- 2026-12-04 (Supabase migration prestudy_self_report_known); no existing row changed.
-- =============================================================================

ALTER TABLE public.user_vocabulary_knowledge
  ADD COLUMN IF NOT EXISTS self_report_known smallint NOT NULL DEFAULT 0;

ALTER TABLE public.prestudy_sessions
  ADD COLUMN IF NOT EXISTS marked_known_senses integer[] NOT NULL DEFAULT '{}';

CREATE OR REPLACE FUNCTION public.update_vocabulary_from_self_report_batch(
    p_user_id     uuid,
    p_language_id smallint,
    p_sense_ids   jsonb     -- [int, ...]
)
RETURNS TABLE(
    out_sense_id        integer,
    out_p_known_before  numeric,
    out_p_known_after   numeric,
    out_status          text
)
LANGUAGE plpgsql
SET search_path = public, pg_temp
AS $function$
BEGIN
    IF p_user_id IS NULL OR p_language_id IS NULL THEN
        RAISE EXCEPTION 'user and language are required' USING ERRCODE = '22023';
    END IF;
    IF p_sense_ids IS NULL OR jsonb_typeof(p_sense_ids) <> 'array' THEN
        RAISE EXCEPTION 'p_sense_ids must be a JSON array' USING ERRCODE = '22023';
    END IF;

    RETURN QUERY
    WITH input AS (
        SELECT DISTINCT v::integer AS sense_id
        FROM jsonb_array_elements_text(p_sense_ids) v
        WHERE v ~ '^[0-9]{1,9}$'
    ),
    current_state AS (
        SELECT i.sense_id,
               COALESCE(uvk.p_known,
                   CASE
                       WHEN dv.frequency_rank IS NULL THEN 0.10
                       WHEN dv.frequency_rank >= 6.0 THEN 0.85
                       WHEN dv.frequency_rank >= 5.0 THEN 0.65
                       WHEN dv.frequency_rank >= 4.0 THEN 0.35
                       WHEN dv.frequency_rank >= 3.0 THEN 0.15
                       ELSE 0.05
                   END) AS p_before
        FROM input i
        JOIN public.dim_word_senses dws ON dws.id = i.sense_id
        JOIN public.dim_vocabulary  dv  ON dv.id  = dws.vocab_id
                                       AND dv.language_id = p_language_id
        LEFT JOIN public.user_vocabulary_knowledge uvk
               ON uvk.user_id = p_user_id AND uvk.sense_id = i.sense_id
    ),
    upserted AS (
        INSERT INTO public.user_vocabulary_knowledge AS k
            (user_id, sense_id, language_id, p_known, status, evidence_count,
             self_report_known, last_evidence_at, updated_at)
        SELECT p_user_id, c.sense_id, p_language_id,
               GREATEST(c.p_before, 0.90),
               public.bkt_status(GREATEST(c.p_before, 0.90)),
               1, 1, now(), now()
        FROM current_state c
        ON CONFLICT (user_id, sense_id) DO UPDATE SET
            p_known           = GREATEST(k.p_known, 0.90),
            status            = public.bkt_status(GREATEST(k.p_known, 0.90)),
            evidence_count    = k.evidence_count + 1,
            self_report_known = k.self_report_known + 1,
            last_evidence_at  = now(),
            updated_at        = now()
        RETURNING k.sense_id, k.p_known, k.status
    )
    SELECT upserted.sense_id, COALESCE(c.p_before, 0.10), upserted.p_known, upserted.status
    FROM upserted
    LEFT JOIN current_state c ON c.sense_id = upserted.sense_id;
END;
$function$;

REVOKE ALL ON FUNCTION public.update_vocabulary_from_self_report_batch(uuid, smallint, jsonb)
    FROM PUBLIC, anon, authenticated;
GRANT EXECUTE ON FUNCTION public.update_vocabulary_from_self_report_batch(uuid, smallint, jsonb)
    TO service_role;
