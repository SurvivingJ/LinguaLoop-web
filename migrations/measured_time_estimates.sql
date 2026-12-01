-- ============================================================================
-- measured_time_estimates.sql - measured minutes for flashcards / dual translation, test account excluded
-- Date: 2026-12-01   ADR-075 (numbered ADR-072 when applied).   APPLIED 2026-12-01 with the owner's go-ahead (the measured value is used as it is: no blend).
--
-- NUMBERING: renumbered at the merge with main, which had taken ADR-072 for the dual-translation retry decision
-- (wiki/decisions/ADR-075-measured-time-estimates.md). The text "ADR-072" inside test_time_estimate(text) (a body comment
-- and the function comment) is what is live in the database, so it is left exactly as applied; the body hash pins it.
--
-- WHAT (new objects, the patched nightly refresh, and test_time_estimate(text) reading the measured minutes)
--   1. public.time_estimate_excluded_users: accounts whose usage is never a timing sample. Seeded with the
--      dedicated test account (110fb390-..., claude-test@testing-linguadojo.com).
--   2. public.is_time_estimate_excluded(uuid): true for a row in (1) OR any user whose email is on the
--      @testing-linguadojo.com domain, so a second test account is excluded without a migration.
--   3. public.surface_time_estimates: the measured minutes per slot for the two plannable surfaces. They are not
--      dim_test_types rows, so the existing expected_minutes_p50 column can never hold them.
--   4. public.refresh_measured_time_estimates(): fills (3) from study_time_ledger; web/scheduler.py runs it
--      nightly at 04:07 UTC. Run it once by hand after applying so the planner has values at once.
--   4b. public.test_time_estimate(text): reads (3) for flashcards and dual_translation (section 3b).
--   5. public.refresh_practice_time_estimates(): the existing nightly refresh, with the SAME body and one added
--      predicate per aggregation: AND NOT public.is_time_estimate_excluded(user_id). Today it has no exclusion, so
--      once a type reaches 30 samples in 30 days the test account's scripted clicks would be in the stored median
--      the planner reads first. Verified 2026-12-01: the live body equals
--      migrations/archive/phase13_refresh_practice_time_estimates.sql once CRLF is normalised to LF
--      (md5 13b587c8b54c6352bb52872ca65d39ba); the guard before section 5 refuses to run if it has drifted.
--
-- NOT IN THIS FILE
--   * The 10-card block size inside build_daily_session: migrations/flashcard_block_size_10_build_daily_session.sql.
--     Apply that together with this file (and deploy the Python that splits the cards the same way).
--   * Re-sizing weekly counts: left alone on purpose (owner, 2026-12-01: "as more comes due the session will
--     naturally fill up").
--   * Measured minutes for TESTS: left alone on purpose (owner, 2026-12-01); the patched nightly refresh only
--     adds the test-account exclusion to them.
--
-- HOW THE ESTIMATE IS FORMED (mirrors services/time_estimates.py; tests pin the two together)
--   slot minutes = quantile(p) of per-event seconds x units_per_slot / 60, over the last p_days, rows capped at the
--   ledger's own per-kind clamp (flashcard 120 s, dual_translation 900 s), non-positive rows dropped.
--   Fewer than p_min_samples samples -> the seed. Otherwise the measured quantile ITSELF, clamped to
--   [0.25, 3 x seed] (owner, 2026-12-01: use the measured values, do not blend them with the guess).
--   A flashcards slot is one 10-card block (owner, 2026-12-01: smaller blocks, spread through the session);
--   a dual_translation slot is one passage. Skipped items have no ledger
--   row, so they never count as a (zero-second) sample.
--
-- VERIFY AFTER (expect the two exclusion rows true, the seeded id present):
--   SELECT public.is_time_estimate_excluded('110fb390-0c84-4852-bb52-f7cca62a91cc') AS test_account_excluded,
--          NOT public.is_time_estimate_excluded('de6fd05b-0871-45d4-a2d8-0195fdf5355e') AS owner_included;
--   SELECT public.refresh_measured_time_estimates();   -- writes surface_time_estimates only
--   SELECT * FROM public.surface_time_estimates;
--
-- ROLLBACK: DROP FUNCTION public.refresh_measured_time_estimates(int,int,numeric);
--           DROP TABLE public.surface_time_estimates;
--           DROP FUNCTION public.is_time_estimate_excluded(uuid);
--           DROP TABLE public.time_estimate_excluded_users;
--           then re-run migrations/archive/phase13_refresh_practice_time_estimates.sql (the previous nightly body).
--
-- Applied (migrations/CLAUDE.md): this file is canonical for refresh_practice_time_estimates. Its older
-- file, phase13_refresh_practice_time_estimates.sql, defined only that function, so it was archived
-- (migrations/archive/, with a row in migrations/archive/README.md).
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
    source            text        NOT NULL CHECK (source IN ('seed', 'measured')),
    excluded_rows     int         NOT NULL,
    window_days       int         NOT NULL,
    computed_at       timestamptz NOT NULL DEFAULT now()
);

ALTER TABLE public.surface_time_estimates ENABLE ROW LEVEL SECURITY;
REVOKE ALL ON public.surface_time_estimates FROM PUBLIC, anon, authenticated;

-- ---------------------------------------------------------------------------
-- 3b. test_time_estimate(skill): read the measured surface minutes
--     Live body before this change: md5(prosrc) = 0662ba87686261988ba4b63e3d8fb581 (the task715 body without its comments).
--     New body md5 (as in this file, LF): b6871321c9e7b7ebfdc352d732e8a45f. Only the 1-arg form changes; the 2-arg
--     (dictation, tier-aware) overload calls it for every other skill and is untouched. Callable by
--     service_role only (checked 2026-12-01: anon and authenticated cannot execute either form), so the
--     new table's locked-down grants cannot break a client call. The flashcards seed is 4.7 min for a
--     10-card block (was 7.0 for 15 cards); Config.TEST_TYPE_MINUTES mirrors it.
-- ---------------------------------------------------------------------------
DO $guard2$
BEGIN
    IF NOT EXISTS (
        SELECT 1 FROM pg_proc
         WHERE oid = 'public.test_time_estimate(text)'::regprocedure
           AND md5(prosrc) IN ('0662ba87686261988ba4b63e3d8fb581', 'b6871321c9e7b7ebfdc352d732e8a45f')
    ) THEN
        RAISE EXCEPTION 'test_time_estimate(text) has drifted from the body this migration was built on; aborting';
    END IF;
END
$guard2$;

CREATE OR REPLACE FUNCTION public.test_time_estimate(p_skill text)
RETURNS numeric LANGUAGE sql STABLE AS $$
    SELECT COALESCE(
        (SELECT expected_minutes_p50 FROM public.dim_test_types
         WHERE type_code = p_skill AND expected_minutes_p50 IS NOT NULL),
        -- ADR-072: measured minutes for the two plannable surfaces (flashcards, dual_translation);
        -- no row (or no table content yet) falls through to the seed below.
        (SELECT estimate_minutes FROM public.surface_time_estimates
         WHERE skill = p_skill),
        CASE p_skill
            WHEN 'reading'          THEN 6.0
            WHEN 'listening'        THEN 5.0
            WHEN 'dictation'        THEN 6.0
            WHEN 'pinyin'           THEN 4.0
            WHEN 'classifier_drill' THEN 4.0
            WHEN 'pitch_accent'     THEN 4.0
            WHEN 'flashcards'       THEN 4.7
            WHEN 'dual_translation' THEN 12.0
            ELSE 5.0
        END
    )::numeric
$$;

COMMENT ON FUNCTION public.test_time_estimate(text) IS
    'Expected minutes per budgeted slot of the given skill: the observed dim_test_types P50 when set, '
    'else (flashcards, dual_translation) the measured estimate in surface_time_estimates (ADR-072), '
    'else a per-skill seed matching Config.TEST_TYPE_MINUTES. The ELSE 5.0 catch-all is a SILENT default: '
    'any new plannable surface must be added to the CASE (ADR-021). For dictation prefer the 2-arg overload.';

REVOKE ALL ON FUNCTION public.test_time_estimate(text) FROM PUBLIC, anon, authenticated;
GRANT EXECUTE ON FUNCTION public.test_time_estimate(text) TO service_role;

-- ---------------------------------------------------------------------------
-- 4. the refresh (scheduled nightly at 04:07 UTC by web/scheduler.py)
--    percentile_cont returns double precision (study_time_ledger.seconds is integer) and round(double precision, int)
--    does not exist, so each percentile is cast ::numeric. The first apply on 2026-12-01 lacked the casts and failed
--    on its first run (nothing was written); this function was re-applied with them the same day.
-- ---------------------------------------------------------------------------
CREATE OR REPLACE FUNCTION public.refresh_measured_time_estimates(
    p_days         int     DEFAULT 60,
    p_min_samples  int     DEFAULT 8,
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
        VALUES ('flashcards',       4.7::numeric,  10, 'flashcard',        'flashcard_review', 120),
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
               (SELECT percentile_cont(0.5)        WITHIN GROUP (ORDER BY k.seconds) FROM kept k WHERE k.skill = c.skill)::numeric AS p50_s,
               (SELECT percentile_cont(p_quantile) WITHIN GROUP (ORDER BY k.seconds) FROM kept k WHERE k.skill = c.skill)::numeric AS q_s,
               (SELECT percentile_cont(0.9)        WITHIN GROUP (ORDER BY k.seconds) FROM kept k WHERE k.skill = c.skill)::numeric AS p90_s,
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
                       a.q_s * a.units_per_slot / 60.0)), 2)
           END,
           CASE WHEN a.n < p_min_samples OR a.q_s IS NULL THEN 'seed' ELSE 'measured' END,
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

REVOKE ALL ON FUNCTION public.refresh_measured_time_estimates(int, int, numeric) FROM PUBLIC, anon, authenticated;
GRANT EXECUTE ON FUNCTION public.refresh_measured_time_estimates(int, int, numeric) TO service_role;

-- ---------------------------------------------------------------------------
-- 5. the existing nightly refresh, now without the test account
--    (body = archive/phase13_refresh_practice_time_estimates.sql + one predicate per aggregation)
-- ---------------------------------------------------------------------------
DO $guard3$
BEGIN
    IF NOT EXISTS (
        SELECT 1 FROM pg_proc
         WHERE oid = 'public.refresh_practice_time_estimates()'::regprocedure
           AND md5(replace(prosrc, E'\r\n', E'\n')) IN ('13b587c8b54c6352bb52872ca65d39ba', '26a92cc474d7550d0f67e41911c522ad')
    ) THEN
        RAISE EXCEPTION 'refresh_practice_time_estimates() has drifted from the body this migration was built on; aborting';
    END IF;
END
$guard3$;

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
