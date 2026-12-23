-- Undo nightly_time_estimates_and_frame_bands.sql: the bodies live before it. The nightly
-- time-estimate job then fails again, as it did before.
BEGIN;

CREATE OR REPLACE FUNCTION public.refresh_practice_time_estimates()
RETURNS jsonb LANGUAGE plpgsql SECURITY DEFINER
   SET search_path = public, pg_temp AS $$
DECLARE
    v_ex_updated     int := 0;
    v_test_updated   int := 0;
    v_window_start   timestamptz := NOW() - INTERVAL '30 days';
    v_min_samples    constant int := 30;
BEGIN
    -- ----- Exercise types: from exercise_attempts.time_taken_ms ------------
    WITH src AS (
        SELECT exercise_type,
               percentile_cont(0.5) WITHIN GROUP (ORDER BY time_taken_ms)
                 / 1000.0 AS p50,
               COUNT(*)   AS n
        FROM public.exercise_attempts
        WHERE time_taken_ms IS NOT NULL
          AND time_taken_ms > 0
          AND created_at >= v_window_start
          AND NOT public.is_time_estimate_excluded(user_id)
        GROUP BY exercise_type
        HAVING COUNT(*) >= v_min_samples
    ),
    upd AS (
        UPDATE public.dim_exercise_types det
           SET expected_seconds_p50 = src.p50
          FROM src
         WHERE det.type_code = src.exercise_type
        RETURNING det.type_code
    )
    SELECT COUNT(*) INTO v_ex_updated FROM upd;

    -- ----- Test types: from test_attempts.duration_ms ----------------------
    WITH src AS (
        SELECT ta.test_type_id,
               percentile_cont(0.5) WITHIN GROUP (ORDER BY ta.duration_ms)
                 / 60000.0 AS p50_minutes,
               COUNT(*)    AS n
        FROM public.test_attempts ta
        WHERE ta.duration_ms IS NOT NULL
          AND ta.duration_ms > 0
          AND ta.created_at >= v_window_start
          AND NOT public.is_time_estimate_excluded(ta.user_id)
        GROUP BY ta.test_type_id
        HAVING COUNT(*) >= v_min_samples
    ),
    upd AS (
        UPDATE public.dim_test_types dtt
           SET expected_minutes_p50 = ROUND(src.p50_minutes, 1)
          FROM src
         WHERE dtt.id = src.test_type_id
        RETURNING dtt.id
    )
    SELECT COUNT(*) INTO v_test_updated FROM upd;

    RETURN jsonb_build_object(
        'exercise_types_updated', v_ex_updated,
        'test_types_updated',     v_test_updated,
        'window_start',           v_window_start,
        'min_samples',            v_min_samples,
        'ran_at',                 NOW()
    );
END $$;

COMMENT ON FUNCTION public.refresh_practice_time_estimates IS
    'Nightly refresh of dim_exercise_types.expected_seconds_p50 and '
    'dim_test_types.expected_minutes_p50 from observed durations over the '
    'last 30 days, >=30 samples per type, excluding test accounts '
    '(is_time_estimate_excluded). Called by _refresh_exercise_time_estimates '
    'in services/study_plan_service.py.';

REVOKE ALL ON FUNCTION public.refresh_practice_time_estimates() FROM PUBLIC, anon, authenticated;
GRANT EXECUTE ON FUNCTION public.refresh_practice_time_estimates() TO service_role;

CREATE OR REPLACE FUNCTION public.knowledge_frame_bands_cache_clear()
 RETURNS trigger
 LANGUAGE plpgsql
 SECURITY DEFINER
 SET search_path TO 'public', 'pg_temp'
AS $function$
BEGIN
    DELETE FROM public.knowledge_frame_bands_cache WHERE true;
    RETURN NULL;
END;
$function$;
REVOKE ALL ON FUNCTION public.knowledge_frame_bands_cache_clear() FROM PUBLIC, anon, authenticated;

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
REVOKE ALL ON FUNCTION public.knowledge_frame_bands() FROM PUBLIC, anon, authenticated;
GRANT EXECUTE ON FUNCTION public.knowledge_frame_bands() TO service_role;
DELETE FROM public.knowledge_frame_bands_cache WHERE true;

COMMIT;

DROP INDEX CONCURRENTLY IF EXISTS public.idx_dim_word_senses_later_sense;
DROP INDEX CONCURRENTLY IF EXISTS public.idx_cal_anchor_pool_frame;
