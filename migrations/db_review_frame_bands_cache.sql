-- =============================================================================
-- db_review_frame_bands_cache.sql — database design review (Dec 2026), fix 10.
-- Date: 2026-12-21
--
-- knowledge_frame_bands() aggregates the whole calibration pool (1.4-1.8 s) though the
-- answer only changes when calibration_anchor_pool or calibration_anchor_blocklist
-- changes. The app caches it for an hour per process, so every restart paid it again in
-- each worker.
--   * knowledge_frame_bands_cache: one row with the last answer.
--   * Statement triggers on the pool and the blocklist empty the cache on any change.
--   * knowledge_frame_bands(): returns the cached row while it is under 24 hours old,
--     otherwise computes it as before and stores it. VOLATILE now, because it writes.
--     Same name, arguments, result and grants (service_role only).
-- STATUS: APPLIED to the live project 2026-12-21 (owner approved in Supabase), checked after.
-- Rollback: db_review_frame_bands_cache_rollback.sql
-- =============================================================================

CREATE TABLE IF NOT EXISTS public.knowledge_frame_bands_cache (
    id       boolean PRIMARY KEY DEFAULT true CHECK (id),
    value    jsonb NOT NULL,
    built_at timestamptz NOT NULL DEFAULT now()
);
ALTER TABLE public.knowledge_frame_bands_cache ENABLE ROW LEVEL SECURITY;
REVOKE ALL ON public.knowledge_frame_bands_cache FROM anon, authenticated;

CREATE OR REPLACE FUNCTION public.knowledge_frame_bands_cache_clear()
 RETURNS trigger
 LANGUAGE plpgsql
 SECURITY DEFINER
 SET search_path TO 'public', 'pg_temp'
AS $function$
BEGIN
    DELETE FROM public.knowledge_frame_bands_cache;
    RETURN NULL;
END;
$function$;
REVOKE ALL ON FUNCTION public.knowledge_frame_bands_cache_clear() FROM PUBLIC, anon, authenticated;

CREATE OR REPLACE TRIGGER knowledge_frame_bands_cache_clear
    AFTER INSERT OR UPDATE OR DELETE OR TRUNCATE ON public.calibration_anchor_pool
    FOR EACH STATEMENT EXECUTE FUNCTION public.knowledge_frame_bands_cache_clear();

CREATE OR REPLACE TRIGGER knowledge_frame_bands_cache_clear
    AFTER INSERT OR UPDATE OR DELETE OR TRUNCATE ON public.calibration_anchor_blocklist
    FOR EACH STATEMENT EXECUTE FUNCTION public.knowledge_frame_bands_cache_clear();

CREATE OR REPLACE FUNCTION public.knowledge_frame_bands()
 RETURNS jsonb
 LANGUAGE plpgsql
 VOLATILE
 SET search_path TO 'public', 'pg_temp'
AS $function$
DECLARE
    v_value jsonb;
BEGIN
    SELECT c.value INTO v_value
      FROM knowledge_frame_bands_cache c
     WHERE c.built_at > now() - interval '24 hours';
    IF FOUND THEN
        RETURN v_value;
    END IF;

    WITH c AS (
        SELECT p.word_language_id AS l, p.definition_language_id AS d, p.zipf_band AS b,
               count(DISTINCT p.vocab_id) AS n
          FROM calibration_anchor_pool p
          JOIN dim_word_senses s ON s.id = p.sense_id AND s.sense_rank = 1
         WHERE p.has_embedding
           AND NOT EXISTS (SELECT 1 FROM calibration_anchor_blocklist bl WHERE bl.sense_id = p.sense_id)
         GROUP BY 1, 2, 3
    ), pairs AS (
        SELECT DISTINCT l, d FROM c
    )
    SELECT coalesce(jsonb_object_agg(
               pr.l::text || ':' || pr.d::text,
               (SELECT jsonb_agg(coalesce(c.n, 0) ORDER BY g.b)
                  FROM generate_series(1, 7) AS g(b)
                  LEFT JOIN c ON c.l = pr.l AND c.d = pr.d AND c.b = g.b)),
           '{}'::jsonb)
      INTO v_value
      FROM pairs pr;

    INSERT INTO knowledge_frame_bands_cache (id, value, built_at)
    VALUES (true, v_value, now())
    ON CONFLICT (id) DO UPDATE SET value = EXCLUDED.value, built_at = EXCLUDED.built_at;

    RETURN v_value;
END;
$function$;
