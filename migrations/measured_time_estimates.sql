-- ============================================================================
-- measured_time_estimates.sql - measured minutes for flashcards / dual translation, test account excluded
-- Date: 2026-12-01   ADR-072 (PROPOSED).   NOT APPLIED.   PREP ONLY - NOTHING CALLS THESE FUNCTIONS.
--
-- WHAT (all new objects, plus one patched nightly function; no planner behaviour changes)
--   1. public.time_estimate_excluded_users: accounts whose usage is never a timing sample. Seeded with the
--      dedicated test account (110fb390-..., claude-test@testing-linguadojo.com).
--   2. public.is_time_estimate_excluded(uuid): true for a row in (1) OR any user whose email is on the
--      @testing-linguadojo.com domain, so a second test account is excluded without a migration.
--   3. public.surface_time_estimates: the measured minutes per slot for the two plannable surfaces. They are not
--      dim_test_types rows, so the existing expected_minutes_p50 column can never hold them.
--   4. public.refresh_measured_time_estimates(): fills (3) from study_time_ledger. NOT scheduled.
--   5. public.refresh_practice_time_estimates(): the existing nightly refresh, with the SAME body and one added
--      predicate per aggregation: AND NOT public.is_time_estimate_excluded(user_id). Today it has no exclusion, so
--      once a type reaches 30 samples in 30 days the test account's scripted clicks would be in the stored median
--      the planner reads first. VERIFY BEFORE APPLY that the live body still equals
--      migrations/phase13_refresh_practice_time_estimates.sql (compare md5(prosrc)); rebase this copy if not.
--
-- NOT IN THIS FILE (the "implement" step of ADR-072, decided separately)
--   * test_time_estimate() reading surface_time_estimates, and Config.TEST_TYPE_MINUTES / services mirrors.
--   * scheduling (4) in web/scheduler.py.
--   * re-sizing weekly counts so a day of honest, shorter slots still fills the learner's minutes.
--
-- HOW THE ESTIMATE IS FORMED (mirrors services/time_estimates.py; tests pin the two together)
--   slot minutes = quantile(p) of per-event seconds x units_per_slot / 60, over the last p_days, rows capped at the
--   ledger's own per-kind clamp (flashcard 120 s, dual_translation 900 s), non-positive rows dropped.
--   Fewer than p_min_samples samples -> the seed. Otherwise blended with the seed by sample size,
--   (n * observed + p_prior_weight * seed) / (n + p_prior_weight), then clamped to [0.25, 3 x seed].
--   A flashcards slot is one 15-card block; a dual_translation slot is one passage. Skipped items have no ledger
--   row, so they never count as a (zero-second) sample.
--
-- VERIFY AFTER (expect the two exclusion rows true, the seeded id present):
--   SELECT public.is_time_estimate_excluded('110fb390-0c84-4852-bb52-f7cca62a91cc') AS test_account_excluded,
--          NOT public.is_time_estimate_excluded('de6fd05b-0871-45d4-a2d8-0195fdf5355e') AS owner_included;
--   SELECT public.refresh_measured_time_estimates();   -- writes surface_time_estimates only
--   SELECT * FROM public.surface_time_estimates;
--
-- ROLLBACK: DROP FUNCTION public.refresh_measured_time_estimates(int,int,numeric,numeric);
--           DROP TABLE public.surface_time_estimates;
--           DROP FUNCTION public.is_time_estimate_excluded(uuid);
--           DROP TABLE public.time_estimate_excluded_users;
--           then re-run migrations/phase13_refresh_practice_time_estimates.sql (the previous nightly body).
--
-- After applying (migrations/CLAUDE.md): this file is canonical for refresh_practice_time_estimates. Its older
-- file, phase13_refresh_practice_time_estimates.sql, defines only that function, so it becomes fully superseded:
-- `git mv` it to migrations/archive/ and add a row to migrations/archive/README.md.
-- ============================================================================

BEGIN;

-- ---------------------------------------------------------------------------
-- 1. who is never a sample
-- ---------------------------------------------------------------------------
CREATE TABLE IF NOT EXISTS public.time_estimate_excluded_users (
    user_id    uuid PRIMARY KEY,
    reason     text NOT NULL,
    created_at timestamptz NOT NULL DEFAULT now()
);

ALTER TABLE public.time_estimate_excluded_users ENABLE ROW LEVEL SECURITY;
REVOKE ALL ON public.time_estimate_excluded_users FROM PUBLIC, anon, authenticated;

INSERT INTO public.time_estimate_excluded_users (user_id, reason)
VALUES ('110fb390-0c84-4852-bb52-f7cca62a91cc',
        'dedicated test account (TEST_USER_EMAIL, claude-test@testing-linguadojo.com): scripted and developer usage, not learner behaviour')
ON CONFLICT (user_id) DO NOTHING;

-- ---------------------------------------------------------------------------
-- 2. the one predicate every timing aggregation uses
-- ---------------------------------------------------------------------------
CREATE OR REPLACE FUNCTION public.is_time_estimate_excluded(p_user_id uuid)
RETURNS boolean
LANGUAGE sql
STABLE
SECURITY DEFINER
SET search_path = public, pg_temp
AS $$
    SELECT EXISTS (SELECT 1 FROM public.time_estimate_excluded_users x WHERE x.user_id = p_user_id)
        OR EXISTS (SELECT 1 FROM public.users u
                    WHERE u.id = p_user_id
                      AND lower(u.email) LIKE '%@testing-linguadojo.com');
$$;

REVOKE ALL ON FUNCTION public.is_time_estimate_excluded(uuid) FROM PUBLIC, anon, authenticated;
GRANT EXECUTE ON FUNCTION public.is_time_estimate_excluded(uuid) TO service_role;

-- ---------------------------------------------------------------------------
-- 3. measured minutes per slot for the two surfaces
-- ---------------------------------------------------------------------------
CREATE TABLE IF NOT EXISTS public.surface_time_estimates (
    skill             text PRIMARY KEY CHECK (skill IN ('flashcards', 'dual_translation')),
    n                 int         NOT NULL,
    p50_minutes       numeric,
    quantile          numeric     NOT NULL,
    quantile_minutes  numeric,
    p90_minutes       numeric,
    seed_minutes      numeric     NOT NULL,
    estimate_minutes  numeric     NOT NULL,
    source            text        NOT NULL CHECK (source IN ('seed', 'blended')),
    excluded_rows     int         NOT NULL,
    window_days       int         NOT NULL,
    computed_at       timestamptz NOT NULL DEFAULT now()
);

ALTER TABLE public.surface_time_estimates ENABLE ROW LEVEL SECURITY;
REVOKE ALL ON public.surface_time_estimates FROM PUBLIC, anon, authenticated;

-- ---------------------------------------------------------------------------
-- 4. the refresh (not scheduled)
-- ---------------------------------------------------------------------------
CREATE OR REPLACE FUNCTION public.refresh_measured_time_estimates(
    p_days         int     DEFAULT 60,
    p_min_samples  int     DEFAULT 10,
    p_prior_weight numeric DEFAULT 10,
    p_quantile     numeric DEFAULT 0.75
)
RETURNS jsonb
LANGUAGE plpgsql
SECURITY DEFINER
SET search_path = public, pg_temp
AS $$
DECLARE
    v_window_start constant timestamptz := now() - make_interval(days => p_days);
    v_floor        constant numeric := 0.25;
    v_max_multiple constant numeric := 3.0;
    v_summary      jsonb;
BEGIN
    WITH cfg(skill, seed_min, units_per_slot, kind, source_table, cap_s) AS (
        -- seeds mirror Config.TEST_TYPE_MINUTES / test_time_estimate; tests/test_time_estimates.py pins them
        VALUES ('flashcards',       7.0::numeric,  15, 'flashcard',        'flashcard_review', 120),
               ('dual_translation', 12.0::numeric,  1, 'dual_translation', 'dt_submission',    900)
    ), raw AS (
        SELECT c.skill, l.user_id, l.seconds
          FROM cfg c
          JOIN public.study_time_ledger l
            ON l.kind = c.kind AND l.source_table = c.source_table
         WHERE l.credited_at >= v_window_start
    ), kept AS (
        SELECT r.skill, r.seconds
          FROM raw r
          JOIN cfg c ON c.skill = r.skill
         WHERE r.seconds > 0
           AND r.seconds <= c.cap_s
           AND NOT public.is_time_estimate_excluded(r.user_id)      -- the test account is never a sample
    ), agg AS (
        SELECT c.skill, c.seed_min, c.units_per_slot,
               (SELECT count(*) FROM kept k WHERE k.skill = c.skill)::int AS n,
               (SELECT percentile_cont(0.5)        WITHIN GROUP (ORDER BY k.seconds) FROM kept k WHERE k.skill = c.skill) AS p50_s,
               (SELECT percentile_cont(p_quantile) WITHIN GROUP (ORDER BY k.seconds) FROM kept k WHERE k.skill = c.skill) AS q_s,
               (SELECT percentile_cont(0.9)        WITHIN GROUP (ORDER BY k.seconds) FROM kept k WHERE k.skill = c.skill) AS p90_s,
               (SELECT count(*) FROM raw r
                 WHERE r.skill = c.skill AND public.is_time_estimate_excluded(r.user_id))::int AS excluded_rows
          FROM cfg c
    )
    INSERT INTO public.surface_time_estimates AS s
           (skill, n, p50_minutes, quantile, quantile_minutes, p90_minutes, seed_minutes,
            estimate_minutes, source, excluded_rows, window_days, computed_at)
    SELECT a.skill, a.n,
           round(a.p50_s * a.units_per_slot / 60.0, 3),
           p_quantile,
           round(a.q_s * a.units_per_slot / 60.0, 3),
           round(a.p90_s * a.units_per_slot / 60.0, 3),
           a.seed_min,
           CASE WHEN a.n < p_min_samples OR a.q_s IS NULL THEN a.seed_min
                ELSE round(greatest(v_floor, least(a.seed_min * v_max_multiple,
                       (a.n * (a.q_s * a.units_per_slot / 60.0) + p_prior_weight * a.seed_min)
                       / (a.n + p_prior_weight))), 2)
           END,
           CASE WHEN a.n < p_min_samples OR a.q_s IS NULL THEN 'seed' ELSE 'blended' END,
           a.excluded_rows, p_days, now()
      FROM agg a
    ON CONFLICT (skill) DO UPDATE
       SET n = EXCLUDED.n, p50_minutes = EXCLUDED.p50_minutes, quantile = EXCLUDED.quantile,
           quantile_minutes = EXCLUDED.quantile_minutes, p90_minutes = EXCLUDED.p90_minutes,
           seed_minutes = EXCLUDED.seed_minutes, estimate_minutes = EXCLUDED.estimate_minutes,
           source = EXCLUDED.source, excluded_rows = EXCLUDED.excluded_rows,
           window_days = EXCLUDED.window_days, computed_at = EXCLUDED.computed_at;

    SELECT jsonb_object_agg(skill, jsonb_build_object(
               'n', n, 'estimate_minutes', estimate_minutes, 'source', source, 'excluded_rows', excluded_rows))
      INTO v_summary
      FROM public.surface_time_estimates;

    RETURN COALESCE(v_summary, '{}'::jsonb);
END $$;

REVOKE ALL ON FUNCTION public.refresh_measured_time_estimates(int, int, numeric, numeric) FROM PUBLIC, anon, authenticated;
GRANT EXECUTE ON FUNCTION public.refresh_measured_time_estimates(int, int, numeric, numeric) TO service_role;

-- ---------------------------------------------------------------------------
-- 5. the existing nightly refresh, now without the test account
--    (body = phase13_refresh_practice_time_estimates.sql + one predicate per aggregation)
-- ---------------------------------------------------------------------------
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

COMMIT;
