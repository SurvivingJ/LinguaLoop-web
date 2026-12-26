-- ==========================================================================
-- daily_new_word_reserve.sql - the plan keeps room for one new word a day (TASK-1380)
-- Date: 2026-12-23. APPLIED (live body checked 2026-12-26). Was to be applied only once the app that limits a new-word block to its
-- minutes is deployed (intro_drill.new_words_for_minutes): the app before it opens the whole
-- day's quota in a 3-minute block.
--
-- build_daily_session keeps the minutes of one new word before reviews are filled in, unless
-- the backlog has paused new words. No stored data changes.
-- Rollback: daily_new_word_reserve_rollback.sql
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

SELECT pg_temp.patch('public.build_daily_session(uuid, smallint, date)', 'f1ca7520ed33ce645afc8caccba3f1bc', ARRAY[
    ARRAY[$e$    v_r_main         numeric := 0;
$e$, $e$    v_r_main         numeric := 0;
    v_new_reserve    numeric := 0;
$e$],
    ARRAY[$e$    -- 1. due reviews first (due = overdue + due today, in minutes)
    v_r_main  := CASE WHEN v_practice_in THEN LEAST(v_practice_budget, v_due_min) ELSE 0 END;
$e$, $e$    -- 0. room for one new word a day, before reviews: not when one was started today, when
    --    the backlog has paused new words, when none can be served, or when it does not fit
    v_new_reserve := CASE WHEN v_practice_in AND v_mpnw > 0 AND v_started_today = 0
                               AND v_new_eff - v_prior_shortfall >= 1
                               AND v_practice_budget >= v_mpnw
                          THEN v_mpnw ELSE 0 END;
    -- 1. then due reviews (due = overdue + due today, in minutes)
    v_r_main  := CASE WHEN v_practice_in
                      THEN LEAST(v_practice_budget - v_new_reserve, v_due_min) ELSE 0 END;
$e$]
]);

COMMIT;
