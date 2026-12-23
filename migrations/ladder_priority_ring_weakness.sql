-- ==========================================================================
-- ladder_priority_ring_weakness.sql - "weakest word first" works again (TASK-1373)
-- Date: 2026-12-23. STATUS: NOT YET APPLIED.
--
-- Weakness was the lowest of all five skills. Words without collocation (all zh and
-- ja, concrete en nouns) always have 0.10 there, and skills of a later ring stay at
-- 0.10 too, so nearly all words looked equally weak. Now: the average gap to the
-- ring's threshold over the skills the word's current ring asks for.
--
--   * ladder_compute_priority gets the word's active_levels. STABLE, not IMMUTABLE:
--     it reads now(). The five-argument version is dropped. Weights and thresholds
--     are unchanged.
--   * get_practice_session passes active_levels (both calls) and breaks ties: longest
--     due first, then sense_id. Patched in place, and the file stops if the body is
--     not the expected one (checked by hash 2026-12-23: fsrs_review_day_aest.sql).
-- No stored data changes. Rollback: ladder_priority_ring_weakness_rollback.sql
-- ==========================================================================

BEGIN;

DROP FUNCTION IF EXISTS public.ladder_compute_priority(integer, text, jsonb, timestamptz, text);

CREATE OR REPLACE FUNCTION public.ladder_compute_priority(
    p_current_ring integer,
    p_word_state text,
    p_family_confidence jsonb,
    p_review_due_at timestamptz,
    p_last_exercised_family text,
    p_active_levels integer[]
)
RETURNS numeric
LANGUAGE sql
STABLE
SET search_path = public, pg_temp
AS $function$
    WITH s AS (
        SELECT
            LEAST(7, GREATEST(0,
                EXTRACT(DAY FROM now() - COALESCE(p_review_due_at, now()))
            )) / 7.0 AS overdue_score,
            -- Average gap over the current ring's skills; missing levels mean all nine.
            COALESCE((
                SELECT avg(GREATEST(0,
                    CASE p_current_ring
                        WHEN 1 THEN 0.50
                        WHEN 2 THEN 0.50
                        WHEN 3 THEN 0.65
                        ELSE 0.72
                    END - COALESCE((p_family_confidence->>f.family)::numeric, 0.10)))
                FROM unnest(public.ladder_ring_families(
                    p_current_ring,
                    COALESCE(NULLIF(p_active_levels, '{}'), ARRAY[1,2,3,4,5,6,7,8,9])
                )) AS f(family)
            ), 0) AS weakness_score,
            CASE WHEN p_word_state = 'gated'      THEN 1.0 ELSE 0.0 END AS gate_urgency,
            CASE WHEN p_last_exercised_family IS NULL THEN 0.5 ELSE 0.0 END AS novelty_score,
            CASE WHEN p_word_state = 'relearning' THEN 1.0 ELSE 0.0 END AS relapse_score
    )
    SELECT 0.35*overdue_score + 0.25*weakness_score + 0.20*gate_urgency
         + 0.10*novelty_score + 0.10*relapse_score
    FROM s
$function$;

REVOKE ALL ON FUNCTION public.ladder_compute_priority(integer, text, jsonb, timestamptz, text, integer[]) FROM PUBLIC, anon, authenticated;
GRANT EXECUTE ON FUNCTION public.ladder_compute_priority(integer, text, jsonb, timestamptz, text, integer[]) TO service_role;

DO $patch$
DECLARE
    v_oid oid := 'public.get_practice_session(uuid, smallint, text, smallint, numeric, boolean)'::regprocedure;
    v_def text := pg_get_functiondef(v_oid);
BEGIN
    IF (SELECT count(*) FROM regexp_matches(v_def, 'uwl\.last_exercised_family(\s+\))', 'g')) <> 2 THEN
        RAISE EXCEPTION 'get_practice_session is not the body this file expects (2 x uwl.last_exercised_family)';
    END IF;
    v_def := regexp_replace(v_def, 'uwl\.last_exercised_family(\s+\))', 'uwl.last_exercised_family, uwl.active_levels\1', 'g');
    IF (SELECT count(*) FROM regexp_matches(v_def, 'ORDER BY priority DESC(\s+LIMIT 50)', 'g')) <> 1 THEN
        RAISE EXCEPTION 'get_practice_session is not the body this file expects (1 x ORDER BY priority DESC)';
    END IF;
    v_def := regexp_replace(v_def, 'ORDER BY priority DESC(\s+LIMIT 50)', 'ORDER BY priority DESC, uwl.review_due_at, uwl.sense_id\1', 'g');
    EXECUTE v_def;
END $patch$;

COMMIT;
