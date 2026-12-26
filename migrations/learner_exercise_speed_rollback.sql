-- ==========================================================================
-- Rollback of learner_exercise_speed.sql.
-- ==========================================================================

BEGIN;

CREATE FUNCTION pg_temp.patch(p_fn regprocedure, p_md5 text, p_edits text[]) RETURNS void
LANGUAGE plpgsql AS $patch$
DECLARE
    v_def text := replace(pg_get_functiondef(p_fn), E'\r', '');
    v_i   integer;
BEGIN
    IF (SELECT md5(regexp_replace(prosrc, '\s+', ' ', 'g')) FROM pg_proc WHERE oid = p_fn) <> p_md5 THEN
        RAISE EXCEPTION '% is not the body this migration was written for', p_fn;
    END IF;
    FOR v_i IN 1..array_length(p_edits, 1) LOOP
        IF (length(v_def) - length(replace(v_def, p_edits[v_i][1], ''))) <> length(p_edits[v_i][1]) THEN
            RAISE EXCEPTION '%: edit % does not match exactly once', p_fn, v_i;
        END IF;
        v_def := replace(v_def, p_edits[v_i][1], p_edits[v_i][2]);
    END LOOP;
    EXECUTE v_def;
END $patch$;

SELECT pg_temp.patch('public.ladder_due_exercises(uuid, smallint, integer)', 'c043369a0b292d3e44eb025371a6baa2', ARRAY[
    ARRAY[$e$                   COALESCE(((SELECT public.learner_exercise_seconds(p_user_id, p_language_id)) ->> e.exercise_type)::int,
                            det.expected_seconds, 45) AS expected_seconds
$e$, $e$                   COALESCE(det.expected_seconds_p50::int, det.expected_seconds, 45) AS expected_seconds
$e$]
]);

SELECT pg_temp.patch('public.get_practice_session(uuid, smallint, text, smallint, numeric, boolean)', 'c0c0270a54669594393158a5a0b7d860', ARRAY[
    ARRAY[$e$COALESCE((v_seconds->>e.exercise_type)::int,
                                 det.expected_seconds, 45)$e$, $e$COALESCE(det.expected_seconds_p50::int,
                                 det.expected_seconds, 45)$e$],
    ARRAY[$e$COALESCE((v_seconds->>e.exercise_type)::int,
                             det.expected_seconds, 45)$e$, $e$COALESCE(det.expected_seconds_p50::int,
                             det.expected_seconds, 45)$e$],
    ARRAY[$e$    v_active_levels   integer[] := ARRAY[1,2,3,4,5,6,7,8,9];
    v_seconds         jsonb := public.learner_exercise_seconds(p_user_id, p_language_id);
$e$, $e$    v_active_levels   integer[] := ARRAY[1,2,3,4,5,6,7,8,9];
$e$]
]);

SELECT pg_temp.patch('public.get_review_ahead_items(uuid, smallint, integer, integer, integer[], boolean)', '5b112b1515c98a2b0f82c0b6ff49b624', ARRAY[
    ARRAY[$e$            COALESCE(((SELECT public.learner_exercise_seconds(p_user_id, p_language_id)) ->> e.exercise_type)::int,
                     det.expected_seconds, 45) AS expected_seconds
$e$, $e$            COALESCE(det.expected_seconds_p50::int, det.expected_seconds, 45) AS expected_seconds
$e$]
]);

SELECT pg_temp.patch('public.refresh_new_word_minutes()', '8870ff72e1bc36321db71e8342818484', ARRAY[
    ARRAY[$e$AVG(secs) FROM att)$e$, $e$percentile_cont(0.5) WITHIN GROUP (ORDER BY secs) FROM att)$e$],
    ARRAY[$e$            -- The answer itself, plus 9 s for the cards and feedback around it (the
            -- median gap between drill answers, measured 2026-12-23).
            SELECT w.user_id, w.sense_id,
                   COALESCE(LEAST(ea.time_taken_ms, 120000) / 1000.0 + 9,
                            det.expected_seconds_p50, det.expected_seconds::numeric, 16) AS secs
$e$, $e$            SELECT w.user_id, w.sense_id,
                   COALESCE(det.expected_seconds_p50, det.expected_seconds::numeric, 45) AS secs
$e$]
]);

CREATE OR REPLACE FUNCTION public.review_item_seconds(p_user_id uuid, p_language_id smallint)
RETURNS numeric
LANGUAGE sql STABLE SECURITY DEFINER
SET search_path TO 'public', 'pg_temp'
AS $$
    SELECT CASE WHEN COUNT(*) >= 20
                THEN ROUND((percentile_cont(0.5) WITHIN GROUP (ORDER BY ea.time_taken_ms))::numeric / 1000.0, 2)
                ELSE 20.0 END
      FROM public.exercise_attempts ea
      JOIN public.dim_word_senses dws ON dws.id = ea.sense_id
      JOIN public.dim_vocabulary  dv  ON dv.id  = dws.vocab_id AND dv.language_id = p_language_id
     WHERE ea.user_id = p_user_id
       AND ea.created_at >= now() - interval '30 days'
       AND ea.time_taken_ms BETWEEN 1000 AND 120000
$$;

REVOKE ALL ON FUNCTION public.review_item_seconds(uuid, smallint) FROM PUBLIC, anon, authenticated;
GRANT EXECUTE ON FUNCTION public.review_item_seconds(uuid, smallint) TO service_role;

DROP FUNCTION public.learner_exercise_seconds(uuid, smallint);

COMMIT;
