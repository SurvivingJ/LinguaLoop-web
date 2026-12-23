-- ==========================================================================
-- learner_exercise_speed.sql - sessions are planned at the learner's real speed (TASK-1380)
-- Date: 2026-12-23. Applied live 2026-12-23. Needs ladder_first_answer_each_day.sql.
--
--   * learner_exercise_seconds: seconds per exercise type from the learner's own answers;
--     '*' is the learner's average over all types (from 20 answers on). It replaces
--     45 seconds when a session is filled, and a median that was mostly new-word drill
--     answers when due reviews are turned into minutes.
--   * refresh_new_word_minutes: measures the drill's answers instead of assuming 45
--     seconds each, which would soon have made one new word larger than a 15-minute day.
-- No stored data changes. Rollback: learner_exercise_speed_rollback.sql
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

CREATE OR REPLACE FUNCTION public.learner_exercise_seconds(p_user_id uuid, p_language_id smallint)
RETURNS jsonb
LANGUAGE sql
STABLE
SET search_path = public, pg_temp
AS $function$
    WITH a AS (
        -- Plus 2 s for the feedback after an answer (median, measured 2026-12-23).
        SELECT ea.exercise_type, LEAST(ea.time_taken_ms, 120000) / 1000.0 + 2 AS secs
          FROM public.exercise_attempts ea
          JOIN public.exercises e ON e.id = ea.exercise_id AND e.language_id = p_language_id
         WHERE ea.user_id = p_user_id
           AND ea.created_at >= now() - interval '90 days'
           AND ea.time_taken_ms >= 1000
           AND ea.exercise_type NOT LIKE 'intro\_%'      -- the new-word drill has its own estimate
    ), own AS (
        SELECT CASE WHEN count(*) >= 20 THEN avg(secs) END AS average FROM a
    ), per_type AS (
        SELECT exercise_type, count(*) AS n, sum(secs) AS total FROM a GROUP BY 1
    )
    -- Few answers of a type: pulled toward the learner's average (weight of 5 answers),
    -- or toward the general estimate while there is no average yet.
    SELECT jsonb_strip_nulls(jsonb_build_object('*', ROUND(own.average, 2)))
           || COALESCE((
               SELECT jsonb_object_agg(det.type_code, ROUND(
                          (COALESCE(t.total, 0)
                           + 5 * COALESCE(own.average, det.expected_seconds_p50, det.expected_seconds, 45))
                          / (COALESCE(t.n, 0) + 5))::int)
                 FROM public.dim_exercise_types det
                 LEFT JOIN per_type t ON t.exercise_type = det.type_code), '{}'::jsonb)
      FROM own
$function$;

REVOKE ALL ON FUNCTION public.learner_exercise_seconds(uuid, smallint) FROM PUBLIC, anon, authenticated;
GRANT EXECUTE ON FUNCTION public.learner_exercise_seconds(uuid, smallint) TO service_role;

CREATE OR REPLACE FUNCTION public.review_item_seconds(p_user_id uuid, p_language_id smallint)
RETURNS numeric
LANGUAGE sql
STABLE SECURITY DEFINER
SET search_path TO 'public', 'pg_temp'
AS $function$
    SELECT COALESCE((public.learner_exercise_seconds(p_user_id, p_language_id) ->> '*')::numeric, 20.0)
$function$;

REVOKE ALL ON FUNCTION public.review_item_seconds(uuid, smallint) FROM PUBLIC, anon, authenticated;
GRANT EXECUTE ON FUNCTION public.review_item_seconds(uuid, smallint) TO service_role;

SELECT pg_temp.patch('public.ladder_due_exercises(uuid, smallint, integer)', '2d00bfb492e584ba583c616836e12674', ARRAY[
    ARRAY[$e$                   COALESCE(det.expected_seconds_p50::int, det.expected_seconds, 45) AS expected_seconds
$e$, $e$                   COALESCE(((SELECT public.learner_exercise_seconds(p_user_id, p_language_id)) ->> e.exercise_type)::int,
                            det.expected_seconds, 45) AS expected_seconds
$e$]
]);

SELECT pg_temp.patch('public.get_practice_session(uuid, smallint, text, smallint, numeric, boolean)', '62436b65e58a77c46bffdcf9f616d1b3', ARRAY[
    ARRAY[$e$    v_active_levels   integer[] := ARRAY[1,2,3,4,5,6,7,8,9];
$e$, $e$    v_active_levels   integer[] := ARRAY[1,2,3,4,5,6,7,8,9];
    v_seconds         jsonb := public.learner_exercise_seconds(p_user_id, p_language_id);
$e$],
    ARRAY[$e$COALESCE(det.expected_seconds_p50::int,
                             det.expected_seconds, 45)$e$, $e$COALESCE((v_seconds->>e.exercise_type)::int,
                             det.expected_seconds, 45)$e$],
    ARRAY[$e$COALESCE(det.expected_seconds_p50::int,
                                 det.expected_seconds, 45)$e$, $e$COALESCE((v_seconds->>e.exercise_type)::int,
                                 det.expected_seconds, 45)$e$]
]);

SELECT pg_temp.patch('public.get_review_ahead_items(uuid, smallint, integer, integer, integer[], boolean)', '6c3a710807e345246ef71ba82af5fbf5', ARRAY[
    ARRAY[$e$            COALESCE(det.expected_seconds_p50::int, det.expected_seconds, 45) AS expected_seconds
$e$, $e$            COALESCE(((SELECT public.learner_exercise_seconds(p_user_id, p_language_id)) ->> e.exercise_type)::int,
                     det.expected_seconds, 45) AS expected_seconds
$e$]
]);

SELECT pg_temp.patch('public.refresh_new_word_minutes()', '5f30eaf547f8a6e09d82f5d4e03f4b28', ARRAY[
    ARRAY[$e$            SELECT w.user_id, w.sense_id,
                   COALESCE(det.expected_seconds_p50, det.expected_seconds::numeric, 45) AS secs
$e$, $e$            -- The answer itself, plus 9 s for the cards and feedback around it (the
            -- median gap between drill answers, measured 2026-12-23).
            SELECT w.user_id, w.sense_id,
                   COALESCE(LEAST(ea.time_taken_ms, 120000) / 1000.0 + 9,
                            det.expected_seconds_p50, det.expected_seconds::numeric, 16) AS secs
$e$],
    ARRAY[$e$percentile_cont(0.5) WITHIN GROUP (ORDER BY secs) FROM att)$e$, $e$AVG(secs) FROM att)$e$]
]);

COMMIT;
