-- ==========================================================================
-- fsrs_published_formula.sql - review intervals grow as FSRS intends (TASK-1371, TASK-1369)
-- Date: 2026-12-22. NOT YET APPLIED (waits for the owner's approval).
--
-- fsrs_schedule_review read its weights two places off (w10-w12 where success
-- needs w8-w10, and so on), so a right answer added almost nothing and every
-- card came back after 3-4 days. It also estimated recall with exp(-t/S), a
-- different curve from the one that sets the interval. Both now follow the
-- published version 4 formula, as services/vocabulary/fsrs.py does;
-- tests/test_fsrs_parity.py compares the two with numbers from the authors'
-- own package.
--
-- bkt_apply_decay (4 arguments) used the same wrong curve to fade word
-- knowledge by card stability; it now uses the same one.
--
-- The weights (fsrs_params) do not change. No data change: each card is
-- corrected at its next review. Supersedes the fsrs_schedule_review part of
-- fsrs_params_single_source.sql and the bkt_apply_decay part of
-- phase7_bkt_improvements.sql. Rollback: fsrs_published_formula_rollback.sql
-- ==========================================================================

BEGIN;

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
    -- FSRS version 4 parameters from fsrs_params() (data/fsrs/fsrs45_params.json).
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
    v_s_old real;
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

    ELSE
        -- =============================================================
        -- MEMORY: one formula for every state after the first review
        -- =============================================================
        v_elapsed := GREATEST(COALESCE(p_review_date - p_last_review, 0), 0);
        v_s_old := GREATEST(p_stability, 0.1);
        -- Chance of recall: 0.9 when the elapsed days equal the stability.
        v_retrievability := 1.0 / (1.0 + v_elapsed / (9.0 * v_s_old));

        -- Difficulty: step by the rating, then pull slightly to the start value.
        v_d := LEAST(10.0, GREATEST(1.0,
            v_w[8] * v_w[5] + (1.0 - v_w[8]) * (p_difficulty - v_w[7] * (p_rating - 3))));

        IF p_rating = 1 THEN
            -- After a miss: never higher than it was
            v_s := GREATEST(LEAST(
                v_w[12] * POWER(v_d, -v_w[13]) *
                (POWER(v_s_old + 1, v_w[14]) - 1) *
                EXP((1.0 - v_retrievability) * v_w[15]),
                v_s_old), 0.1);
        ELSE
            v_s := v_s_old * (
                1.0 + EXP(v_w[9]) *
                (11.0 - v_d) *
                POWER(v_s_old, -v_w[10]) *
                (EXP((1.0 - v_retrievability) * v_w[11]) - 1.0) *
                CASE p_rating WHEN 2 THEN v_w[16] WHEN 4 THEN v_w[17] ELSE 1.0 END
            );
        END IF;

        v_new_reps := p_reps + 1;
    END IF;

    -- =================================================================
    -- STATE: LEARNING / RELEARNING
    -- =================================================================
    IF p_state IN ('learning', 'relearning') THEN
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
    ELSIF p_state <> 'new' THEN
        IF p_rating = 1 THEN
            v_new_state := 'relearning';
            v_new_lapses := p_lapses + 1;
            v_new_due := p_review_date + 1;
        ELSE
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

CREATE OR REPLACE FUNCTION public.bkt_apply_decay(
    p_known numeric,
    p_last_evidence_at timestamptz,
    p_stability real DEFAULT NULL,
    p_evidence_count integer DEFAULT 0
)
RETURNS numeric
LANGUAGE plpgsql
IMMUTABLE
SET search_path = public, pg_temp
AS $function$
DECLARE
    v_days_since numeric;
    v_retrievability numeric;
    v_half_life numeric;
    v_base_prior numeric := 0.10;
BEGIN
    -- No decay if no evidence timestamp
    IF p_last_evidence_at IS NULL THEN
        RETURN p_known;
    END IF;

    v_days_since := EXTRACT(EPOCH FROM (now() - p_last_evidence_at)) / 86400.0;

    -- No decay within 1 day
    IF v_days_since <= 1.0 THEN
        RETURN p_known;
    END IF;

    -- Path A: FSRS stability-informed decay
    IF p_stability IS NOT NULL AND p_stability > 0 THEN
        -- Same curve as fsrs_schedule_review: 0.9 when days = stability
        v_retrievability := 1.0 / (1.0 + v_days_since / (9.0 * p_stability));
    ELSE
        -- Path B: evidence-count-scaled half-life fallback
        v_half_life := 30.0 * (1.0 + 0.5 * ln(1.0 + GREATEST(0, p_evidence_count)));
        v_retrievability := POWER(0.5, v_days_since / v_half_life);
    END IF;

    RETURN GREATEST(v_base_prior,
        v_base_prior + (p_known - v_base_prior) * v_retrievability
    );
END;
$function$;

COMMIT;
