-- Rollback of ladder_priority_ring_weakness.sql: both functions as they were.

BEGIN;

DROP FUNCTION IF EXISTS public.ladder_compute_priority(integer, text, jsonb, timestamptz, text, integer[]);

CREATE OR REPLACE FUNCTION public.ladder_compute_priority(
    p_current_ring integer,
    p_word_state text,
    p_family_confidence jsonb,
    p_review_due_at timestamptz,
    p_last_exercised_family text
)
RETURNS numeric
LANGUAGE sql
IMMUTABLE
SET search_path = public, pg_temp
AS $function$
    WITH s AS (
        SELECT
            LEAST(7, GREATEST(0,
                EXTRACT(DAY FROM now() - COALESCE(p_review_due_at, now()))
            )) / 7.0 AS overdue_score,
            GREATEST(0,
                CASE p_current_ring
                    WHEN 1 THEN 0.50
                    WHEN 2 THEN 0.50
                    WHEN 3 THEN 0.65
                    ELSE 0.72
                END
                - LEAST(
                    COALESCE((p_family_confidence->>'form_recognition')::numeric, 0.10),
                    COALESCE((p_family_confidence->>'meaning_recall')::numeric, 0.10),
                    COALESCE((p_family_confidence->>'form_production')::numeric, 0.10),
                    COALESCE((p_family_confidence->>'collocation')::numeric, 0.10),
                    COALESCE((p_family_confidence->>'semantic_discrimination')::numeric, 0.10)
                )
            ) AS weakness_score,
            CASE WHEN p_word_state = 'gated'      THEN 1.0 ELSE 0.0 END AS gate_urgency,
            CASE WHEN p_last_exercised_family IS NULL THEN 0.5 ELSE 0.0 END AS novelty_score,
            CASE WHEN p_word_state = 'relearning' THEN 1.0 ELSE 0.0 END AS relapse_score
    )
    SELECT 0.35*overdue_score + 0.25*weakness_score + 0.20*gate_urgency
         + 0.10*novelty_score + 0.10*relapse_score
    FROM s
$function$;

REVOKE ALL ON FUNCTION public.ladder_compute_priority(integer, text, jsonb, timestamptz, text) FROM PUBLIC, anon, authenticated;
GRANT EXECUTE ON FUNCTION public.ladder_compute_priority(integer, text, jsonb, timestamptz, text) TO service_role;

DO $patch$
DECLARE
    v_oid oid := 'public.get_practice_session(uuid, smallint, text, smallint, numeric, boolean)'::regprocedure;
    v_def text := pg_get_functiondef(v_oid);
BEGIN
    IF (SELECT count(*) FROM regexp_matches(v_def, 'uwl\.last_exercised_family, uwl\.active_levels(\s+\))', 'g')) <> 2 THEN
        RAISE EXCEPTION 'get_practice_session is not the body this file expects (2 x uwl.last_exercised_family, uwl.active_levels)';
    END IF;
    v_def := regexp_replace(v_def, 'uwl\.last_exercised_family, uwl\.active_levels(\s+\))', 'uwl.last_exercised_family\1', 'g');
    IF (SELECT count(*) FROM regexp_matches(v_def, 'ORDER BY priority DESC, uwl\.review_due_at, uwl\.sense_id(\s+LIMIT 50)', 'g')) <> 1 THEN
        RAISE EXCEPTION 'get_practice_session is not the body this file expects (1 x ORDER BY priority DESC, uwl.review_due_at, uwl.sense_id)';
    END IF;
    v_def := regexp_replace(v_def, 'ORDER BY priority DESC, uwl\.review_due_at, uwl\.sense_id(\s+LIMIT 50)', 'ORDER BY priority DESC\1', 'g');
    EXECUTE v_def;
END $patch$;

COMMIT;
