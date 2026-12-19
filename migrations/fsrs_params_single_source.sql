-- FSRS-4.5 parameters in one place (code review 2026-12-11, item 10). APPLIED 2026-12-13.
-- Parity check at apply time: fsrs_schedule_review over 2,880 input cases (incl. 48 that raise a
-- float underflow, as before) returned the same md5 before and after.
--
-- data/fsrs/fsrs45_params.json is the one source of the 17 weights, the target
-- retention and the maximum interval:
--   * services/vocabulary/fsrs.py reads the file;
--   * public.fsrs_params() below is generated from it by
--     services.vocabulary.fsrs.params_sql() (tests/test_fsrs_parity.py fails
--     if this file and the JSON disagree);
--   * public.fsrs_schedule_review reads its weights from fsrs_params() instead
--     of its own literal array. The rest of its body is the live body
--     (2026-12-12) unchanged, so results are identical: the values are the same.
--
-- Supersedes only the fsrs_schedule_review part of
-- migrations/phase8_momentum_bands.sql (a multi-object file, kept).
-- Caller: ladder_record_attempt (lapse path, rating 1).

BEGIN;

CREATE OR REPLACE FUNCTION public.fsrs_params()
RETURNS jsonb
LANGUAGE sql
IMMUTABLE PARALLEL SAFE
SET search_path = public, pg_temp
AS $fsrs$ SELECT '{"w": [0.4, 0.6, 2.4, 5.8, 4.93, 0.94, 0.86, 0.01, 1.49, 0.14, 0.94, 2.18, 0.05, 0.34, 1.26, 0.29, 2.61], "request_retention": 0.9, "maximum_interval": 365}'::jsonb $fsrs$;

CREATE OR REPLACE FUNCTION public.fsrs_schedule_review(
    p_stability real,
    p_difficulty real,
    p_last_review date,
    p_reps integer,
    p_lapses integer,
    p_state text,          -- 'new', 'learning', 'review', 'relearning'
    p_rating integer,      -- 1=again, 2=hard, 3=good, 4=easy
    p_review_date date DEFAULT CURRENT_DATE
)
RETURNS jsonb
LANGUAGE plpgsql
STABLE
SET search_path = public, pg_temp
AS $function$
DECLARE
    -- FSRS-4.5 parameters from fsrs_params() (data/fsrs/fsrs45_params.json).
    -- v_w is 1-indexed: v_w[i] is the JSON's w[i-1].
    v_p jsonb := public.fsrs_params();
    v_w real[] := ARRAY(
        SELECT e::real
        FROM jsonb_array_elements_text(v_p->'w') WITH ORDINALITY AS t(e, i)
        ORDER BY i);
    v_retention real := (v_p->>'request_retention')::real;
    v_max_interval integer := (v_p->>'maximum_interval')::integer;

    v_s real;              -- new stability
    v_d real;              -- new difficulty
    v_interval integer;
    v_new_state text;
    v_new_reps integer;
    v_new_lapses integer;
    v_new_due date;
    v_elapsed integer;
    v_retrievability real;
    v_delta real;
    v_d_new real;
    v_s_new real;
BEGIN
    -- =================================================================
    -- STATE: NEW — first ever review
    -- =================================================================
    IF p_state = 'new' THEN
        -- Initial stability from rating
        v_s := v_w[p_rating];

        -- Initial difficulty: w[5] - (rating-3)*w[6], clamped [1,10]
        v_d := LEAST(10.0, GREATEST(1.0,
            v_w[5] - (p_rating - 3) * v_w[6]));

        v_new_reps := 1;
        v_new_lapses := CASE WHEN p_rating = 1 THEN 1 ELSE 0 END;

        IF p_rating <= 2 THEN
            -- Again or Hard → learning state, review tomorrow
            v_new_state := 'learning';
            v_new_due := p_review_date + 1;
        ELSE
            -- Good or Easy → review state
            v_new_state := 'review';
            v_interval := LEAST(GREATEST(
                ROUND(v_s * 9.0 * (1.0 / v_retention - 1.0))::integer, 1
            ), v_max_interval);
            IF p_rating = 4 THEN
                v_interval := GREATEST(v_interval, 4);
            END IF;
            v_new_due := p_review_date + v_interval;
        END IF;

    -- =================================================================
    -- STATE: LEARNING / RELEARNING
    -- =================================================================
    ELSIF p_state IN ('learning', 'relearning') THEN
        -- Next difficulty
        v_delta := -(p_rating - 3) * v_w[7];
        v_d_new := p_difficulty + v_delta * (v_w[8] * (10.0 - p_difficulty));
        IF v_w[8] > 0 THEN
            v_d_new := v_w[5] * (1.0 - v_w[8]) + v_d_new * v_w[8];
        END IF;
        v_d := LEAST(10.0, GREATEST(1.0, v_d_new));

        -- Short-term stability
        IF p_rating = 1 THEN
            v_s := v_w[1];  -- reset to AGAIN initial stability
        ELSE
            v_s := p_stability * EXP(v_w[9] * (p_rating - 3 + v_w[10]));
        END IF;

        v_new_reps := p_reps + 1;
        v_new_lapses := p_lapses + CASE WHEN p_rating = 1 THEN 1 ELSE 0 END;

        IF p_rating = 1 THEN
            v_new_state := CASE WHEN p_state = 'review'
                THEN 'relearning' ELSE 'learning' END;
            v_new_due := p_review_date + 1;
        ELSIF p_rating = 2 THEN
            v_new_state := p_state;
            v_new_due := p_review_date + 1;
        ELSE
            -- Good or Easy → graduate to review
            v_new_state := 'review';
            v_interval := LEAST(GREATEST(
                ROUND(v_s * 9.0 * (1.0 / v_retention - 1.0))::integer, 1
            ), v_max_interval);
            IF p_rating = 4 THEN
                v_interval := GREATEST(v_interval, 4);
            END IF;
            v_new_due := p_review_date + v_interval;
        END IF;

    -- =================================================================
    -- STATE: REVIEW (the common case for post-mastery maintenance)
    -- =================================================================
    ELSE
        v_elapsed := COALESCE(p_review_date - p_last_review, 0);

        -- Next difficulty
        v_delta := -(p_rating - 3) * v_w[7];
        v_d_new := p_difficulty + v_delta * (v_w[8] * (10.0 - p_difficulty));
        IF v_w[8] > 0 THEN
            v_d_new := v_w[5] * (1.0 - v_w[8]) + v_d_new * v_w[8];
        END IF;
        v_d := LEAST(10.0, GREATEST(1.0, v_d_new));

        v_new_reps := p_reps + 1;

        IF p_rating = 1 THEN
            -- LAPSE: stability after failure
            v_retrievability := CASE WHEN p_stability > 0
                THEN EXP(-v_elapsed::real / p_stability) ELSE 0 END;
            v_s := GREATEST(
                v_w[14] * POWER(v_d, -v_w[15]) *
                (POWER(p_stability + 1, v_w[16]) - 1) *
                EXP((1.0 - v_retrievability) * v_w[17]),
                0.1);

            v_new_state := 'relearning';
            v_new_lapses := p_lapses + 1;
            v_new_due := p_review_date + 1;
        ELSE
            -- SUCCESS: stability after success
            v_retrievability := CASE WHEN p_stability > 0
                THEN EXP(-v_elapsed::real / p_stability) ELSE 0 END;
            v_s_new := p_stability * (
                1.0 + EXP(v_w[11]) *
                (11.0 - v_d) *
                POWER(p_stability, -v_w[12]) *
                (EXP((1.0 - v_retrievability) * v_w[13]) - 1.0) *
                CASE WHEN p_rating = 4 THEN v_w[16] ELSE 1.0 END
            );
            v_s := GREATEST(v_s_new, p_stability + 0.1);

            v_new_state := 'review';
            v_new_lapses := p_lapses;

            v_interval := LEAST(GREATEST(
                ROUND(v_s * 9.0 * (1.0 / v_retention - 1.0))::integer, 1
            ), v_max_interval);

            IF p_rating = 2 THEN
                v_interval := GREATEST(v_interval, 1);
            ELSIF p_rating = 4 THEN
                v_interval := GREATEST(v_interval, v_elapsed + 1);
            END IF;

            v_new_due := p_review_date + v_interval;
        END IF;
    END IF;

    RETURN jsonb_build_object(
        'stability', ROUND(v_s::numeric, 4),
        'difficulty', ROUND(v_d::numeric, 4),
        'due_date', v_new_due,
        'state', v_new_state,
        'reps', v_new_reps,
        'lapses', v_new_lapses
    );
END;
$function$;

REVOKE ALL ON FUNCTION public.fsrs_params() FROM PUBLIC, anon, authenticated;
GRANT EXECUTE ON FUNCTION public.fsrs_params() TO service_role;
REVOKE ALL ON FUNCTION public.fsrs_schedule_review(real, real, date, integer, integer, text, integer, date) FROM PUBLIC, anon, authenticated;
GRANT EXECUTE ON FUNCTION public.fsrs_schedule_review(real, real, date, integer, integer, text, integer, date) TO service_role;

COMMIT;

-- VERIFY AFTER (both return true):
--   SELECT (public.fsrs_params()->'w'->>16)::real = 2.61::real;
--   SELECT public.fsrs_schedule_review(5.0, 5.0, CURRENT_DATE - 10, 3, 0, 'review', 1, CURRENT_DATE)
--          ->> 'state' = 'relearning';
