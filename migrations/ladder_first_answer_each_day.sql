-- ==========================================================================
-- ladder_first_answer_each_day.sql - a word can keep climbing on exercises seen before (TASK-1381)
-- Date: 2026-12-23. Applied live 2026-12-23.
--
-- Moving up needs about 4 right answers a skill; many words have fewer exercises than
-- that, and only the first answer ever to an exercise counted.
--
--   * record_exercise_attempt: the ladder counts the first answer to an exercise on each
--     day. The knowledge score (BKT) still counts only the first answer ever.
--   * ladder_due_exercises: once the unseen exercises of the skills a word needs are used
--     up, those skills come back (weakest first, seen longest ago first) before exercises
--     of an earlier ring.
-- No stored data changes. Rollback: ladder_first_answer_each_day_rollback.sql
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

SELECT pg_temp.patch('public.record_exercise_attempt(uuid, uuid, boolean, jsonb, integer, smallint, integer, text, boolean, text)', '8d2a9dbe68c6a299193c0adb4adb542f', ARRAY[
    ARRAY[$e$    v_first      boolean;
$e$, $e$    v_first      boolean;
    v_first_today boolean;
$e$],
    ARRAY[$e$    INSERT INTO public.exercise_attempts
$e$, $e$    -- The ladder counts the first answer to an exercise on each day (CURRENT_DATE is
    -- the day ladder_apply_progress counts from); the knowledge score only the first ever.
    v_first_today := v_first OR NOT EXISTS (
        SELECT 1 FROM public.exercise_attempts ea
         WHERE ea.user_id = p_user_id AND ea.exercise_id = p_exercise_id
           AND ea.created_at >= CURRENT_DATE);

    INSERT INTO public.exercise_attempts
$e$],
    ARRAY[$e$p_user_id, v_sense, p_exercise_id, p_is_correct, v_first,
$e$, $e$p_user_id, v_sense, p_exercise_id, p_is_correct, v_first_today,
$e$]
]);

SELECT pg_temp.patch('public.ladder_due_exercises(uuid, smallint, integer)', 'c344a69f20f235384cf1fa406ae30ead', ARRAY[
    ARRAY[$e$                -- Not attempted: a skill the ring asks for (at the word's step, then
                -- above it), then an earlier ring. After those, attempted ones.
$e$, $e$                -- The skills the ring asks for: exercises never attempted (at the word's
                -- step, then above it), then the attempted ones. Then an earlier ring.
$e$],
    ARRAY[$e$                     WHEN c.fresh AND c.ring < w.current_ring THEN 3
                     WHEN c.wanted AND c.ring <= w.current_ring THEN 4
$e$, $e$                     WHEN c.wanted THEN 3
                     WHEN c.fresh AND c.ring < w.current_ring THEN 4
$e$],
    ARRAY[$e$                -- weakest skill first; the id only makes the choice repeatable
                COALESCE((w.family_confidence->>c.family)::numeric, 0.10),
$e$, $e$                -- weakest skill first, then the exercise seen longest ago; the id only
                -- makes the choice repeatable
                COALESCE((w.family_confidence->>c.family)::numeric, 0.10),
                c.ring <= w.current_ring DESC,
                c.last_at NULLS FIRST,
$e$],
    ARRAY[$e$        FROM (
            SELECT e.id, e.exercise_type,$e$, $e$        FROM (
            SELECT e.id, seen.last_at, e.exercise_type,$e$],
    ARRAY[$e$                   NOT EXISTS (
                       SELECT 1 FROM public.exercise_attempts a
                       WHERE a.user_id = p_user_id AND a.exercise_id = e.id) AS fresh,
$e$, $e$                   seen.last_at IS NULL AS fresh,
$e$],
    ARRAY[$e$            LEFT JOIN public.dim_exercise_types det ON det.type_code = e.exercise_type
$e$, $e$            CROSS JOIN LATERAL (
                SELECT max(a.created_at) AS last_at FROM public.exercise_attempts a
                WHERE a.user_id = p_user_id AND a.exercise_id = e.id) seen
            LEFT JOIN public.dim_exercise_types det ON det.type_code = e.exercise_type
$e$]
]);

COMMIT;
