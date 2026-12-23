-- nightly_time_estimates_and_frame_bands.sql - two database faults seen on 2026-12-23
--
-- 1. refresh_practice_time_estimates() has never finished: it rounded a double
--    precision value, which Postgres refuses, and the error undid the whole run. The
--    failing half, measured minutes per TEST type, is taken out, not corrected:
--    the owner asked for test minutes to stay as they are, and TASK-1305 asks whether they
--    should follow measured times. Exercise seconds are measured as written before. Once
--    this returns, the app goes on to refresh_new_word_minutes(), which never ran either.
-- 2. knowledge_frame_bands() took 3-9 s against an 8 s limit, because it read all of
--    dim_word_senses to keep the first senses. It now leaves out the few later ones, which
--    a small index lists, and reads the pool from an index too: 0.3 s. The answer is the
--    same as long as a deleted sense leaves the pool with it, as every clean-up does.
--    A change to the word pool now marks the saved answer as out of date instead of
--    deleting it, so it can still be served when a new count runs out of time.
--
-- knowledge_frame_bands_cache_clear(): replaces db_review_frame_bands_cache.sql and
-- frame_bands_cache_clear_where.sql (WHERE true is needed for API callers).
-- Run the index statements one by one first: CONCURRENTLY cannot run in a transaction.
-- Rollback: nightly_time_estimates_and_frame_bands_rollback.sql

CREATE INDEX CONCURRENTLY IF NOT EXISTS idx_dim_word_senses_later_sense
    ON public.dim_word_senses (id) WHERE sense_rank <> 1;
CREATE INDEX CONCURRENTLY IF NOT EXISTS idx_cal_anchor_pool_frame
    ON public.calibration_anchor_pool (word_language_id, definition_language_id, zipf_band, vocab_id, sense_id)
    WHERE has_embedding;

BEGIN;

CREATE OR REPLACE FUNCTION public.refresh_practice_time_estimates()
RETURNS jsonb LANGUAGE plpgsql SECURITY DEFINER
   SET search_path = public, pg_temp AS $$
DECLARE
    v_ex_updated     int := 0;
    v_window_start   timestamptz := NOW() - INTERVAL '30 days';
    v_min_samples    constant int := 30;
BEGIN
    WITH src AS (
        SELECT exercise_type,
               percentile_cont(0.5) WITHIN GROUP (ORDER BY time_taken_ms)
                 / 1000.0 AS p50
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

    RETURN jsonb_build_object(
        'exercise_types_updated', v_ex_updated,
        'window_start',           v_window_start,
        'min_samples',            v_min_samples,
        'ran_at',                 NOW()
    );
END $$;

COMMENT ON FUNCTION public.refresh_practice_time_estimates IS
    'Nightly refresh of dim_exercise_types.expected_seconds_p50 from observed durations over the '
    'last 30 days, >=30 samples per type, excluding test accounts (is_time_estimate_excluded). '
    'Test types are left alone (TASK-1305). Called by _refresh_exercise_time_estimates '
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
    UPDATE public.knowledge_frame_bands_cache SET built_at = '-infinity' WHERE true;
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
    v_saved    jsonb;
    v_built_at timestamptz;
    v_value    jsonb;
BEGIN
    SELECT c.value, c.built_at INTO v_saved, v_built_at FROM knowledge_frame_bands_cache c;
    IF v_built_at > now() - interval '24 hours' THEN
        RETURN v_saved;
    END IF;

    BEGIN
        WITH c AS (
            SELECT p.word_language_id AS l, p.definition_language_id AS d, p.zipf_band AS b,
                   count(DISTINCT p.vocab_id) AS n
              FROM calibration_anchor_pool p
             WHERE p.has_embedding
               AND NOT EXISTS (SELECT 1 FROM dim_word_senses s WHERE s.id = p.sense_id AND s.sense_rank <> 1)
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
    EXCEPTION WHEN query_canceled THEN     -- the statement timeout; OTHERS does not catch it
        IF v_saved IS NULL THEN
            RAISE;
        END IF;
        RAISE WARNING 'knowledge_frame_bands: the count ran out of time, the saved one is used';
        RETURN v_saved;
    END;

    RETURN v_value;
END;
$function$;
REVOKE ALL ON FUNCTION public.knowledge_frame_bands() FROM PUBLIC, anon, authenticated;
GRANT EXECUTE ON FUNCTION public.knowledge_frame_bands() TO service_role;

COMMIT;
