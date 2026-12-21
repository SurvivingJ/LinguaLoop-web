-- Rollback of db_review_frame_bands_cache.sql: the function as it was on 2026-12-21,
-- then the triggers, the trigger function and the cache table.
CREATE OR REPLACE FUNCTION public.knowledge_frame_bands()
 RETURNS jsonb
 LANGUAGE sql
 STABLE
 SET search_path TO 'public', 'pg_temp'
AS $function$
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
      FROM pairs pr;
$function$
;

DROP TRIGGER IF EXISTS knowledge_frame_bands_cache_clear ON public.calibration_anchor_pool;
DROP TRIGGER IF EXISTS knowledge_frame_bands_cache_clear ON public.calibration_anchor_blocklist;
DROP FUNCTION IF EXISTS public.knowledge_frame_bands_cache_clear();
DROP TABLE IF EXISTS public.knowledge_frame_bands_cache;
