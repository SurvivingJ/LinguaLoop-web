-- ============================================================================
-- stated_level_ability.sql - the level a learner states stands in for a measured
-- ability until a word check has measured one (ADR-094). NOT APPLIED.
-- Date: 2026-12-27
--
-- *** LEARNER-VISIBLE *** (test recommendations, prestudy "new words", first ratings)
--
-- 1. stated_level_zipf(language, level): the ability of a stated level. Twin of
--    services/stated_level.py ABILITY_ZIPF (tests/test_stated_level.py compares them).
-- 2. selection_vocab_ability: measured ability, else the stated level's, else the old
--    crossing estimate.
-- 3. recommended_tests_ranked and prestudy_plan_inputs: a word the learner has only met in
--    a text (no answer about the word itself) may raise the frequency prior, never lower it;
--    the tier ceiling also holds for a stated level. prestudy_plan_inputs also returns
--    `tested`, the frequency of untested words and `stated_level`.
-- 4. seed_skill_ratings_from_stated_level(user, language): ratings with no test behind them
--    start at the stated level, audited as 'stated_level_seed'. Skipped once an ability is
--    measured. apply_calibration_to_skill_ratings: that seed does not count for its
--    one-write-a-week limit (G6), so the word check taken right after the welcome still counts.
--
-- Bodies 2-4 are the live ones of 2026-12-27 with only those changes.
-- ORDER: the code works before and after this file; until it is applied, ratings are not
-- seeded and test selection does not see the stated level.
-- ROLLBACK: stated_level_ability_rollback.sql
-- security-lint: allow-uid-compare apply_calibration_to_skill_ratings tests auth.uid() IS NULL first (live body)
-- ============================================================================
BEGIN;

CREATE OR REPLACE FUNCTION public.stated_level_zipf(p_language_id smallint, p_level text)
RETURNS numeric
LANGUAGE sql
IMMUTABLE
SET search_path = public, pg_temp
AS $function$
    SELECT CASE p_language_id || ':' || p_level
        WHEN '1:new' THEN 7.5
        WHEN '1:hsk1' THEN 7.15
        WHEN '1:hsk2' THEN 6.95
        WHEN '1:hsk3' THEN 6.55
        WHEN '1:hsk4' THEN 6.05
        WHEN '1:hsk5' THEN 5.4
        WHEN '1:hsk6' THEN 4.7
        WHEN '1:hsk7' THEN 4.0
        WHEN '2:new' THEN 7.5
        WHEN '2:a1' THEN 6.5
        WHEN '2:a2' THEN 6.0
        WHEN '2:b1' THEN 5.4
        WHEN '2:b2' THEN 4.7
        WHEN '2:c1' THEN 4.0
        WHEN '2:c2' THEN 3.4
        WHEN '3:new' THEN 7.5
        WHEN '3:n5' THEN 6.25
        WHEN '3:n4' THEN 5.6
        WHEN '3:n3' THEN 4.55
        WHEN '3:n2' THEN 3.4
        WHEN '3:n1' THEN 3.25
    END::numeric;
$function$;

REVOKE ALL ON FUNCTION public.stated_level_zipf(smallint, text) FROM PUBLIC, anon, authenticated;
GRANT EXECUTE ON FUNCTION public.stated_level_zipf(smallint, text) TO service_role;

ALTER TABLE public.user_skill_rating_adjustments DROP CONSTRAINT IF EXISTS usra_source_chk;
ALTER TABLE public.user_skill_rating_adjustments ADD CONSTRAINT usra_source_chk
    CHECK (source IN ('calibration_seed', 'calibration_correct', 'stated_level_seed', 'skipped'));

CREATE OR REPLACE FUNCTION public.selection_vocab_ability(p_user_id uuid, p_language_id smallint, p_as_of timestamp with time zone DEFAULT NULL::timestamp with time zone)
 RETURNS TABLE(ability_zipf numeric, ability_source text)
 LANGUAGE sql
 STABLE SECURITY DEFINER
 SET search_path TO 'public'
AS $function$
    WITH cal AS (
        -- mode = 'definition' ONLY: pronunciation measures reading, not
        -- vocabulary, and must never stand in for a missing definition row.
        SELECT ucs.ability_zipf AS z
          FROM user_calibration_state ucs
         WHERE ucs.user_id = p_user_id
           AND ucs.language_id = p_language_id
           AND ucs.mode = 'definition'
           AND ucs.ability_zipf IS NOT NULL
           AND (p_as_of IS NULL OR ucs.last_run_at <= p_as_of)
    ),
    stated AS (
        -- ADR-094: what the learner says stands in until a word check has measured.
        -- Not in a replay (p_as_of): the plan does not keep when the level was stated.
        SELECT stated_level_zipf(p.language_id, p.stated_level) AS z
          FROM user_study_plans p
         WHERE p.user_id = p_user_id
           AND p.language_id = p_language_id
           AND p_as_of IS NULL
           AND stated_level_zipf(p.language_id, p.stated_level) IS NOT NULL
    ),
    bands AS (
        SELECT floor(v.frequency_rank::numeric * 2) / 2 AS band_lo,
               avg((k.p_known >= 0.6)::int)::numeric   AS share
          FROM user_vocabulary_knowledge k
          JOIN dim_word_senses ws ON ws.id = k.sense_id
          JOIN dim_vocabulary v   ON v.id = ws.vocab_id
         WHERE k.user_id = p_user_id
           AND k.language_id = p_language_id
           AND v.frequency_rank IS NOT NULL
           AND (p_as_of IS NULL OR k.created_at < p_as_of)
         GROUP BY 1
        HAVING count(*) >= 5
    ),
    walked AS (
        -- Commonest band first; each band sees the next-commoner eligible band.
        SELECT b.band_lo + 0.25 AS mid, b.share,
               lag(b.band_lo + 0.25) OVER (ORDER BY b.band_lo DESC) AS prev_mid,
               lag(b.share)          OVER (ORDER BY b.band_lo DESC) AS prev_share
          FROM bands b
    ),
    crossing AS (
        -- First step down from >= 85% to < 85%, linearly interpolated between the
        -- two band midpoints. prev_share > share here, so no division by zero.
        SELECT w.mid + (w.prev_mid - w.mid) * (0.85 - w.share) / (w.prev_share - w.share) AS z
          FROM walked w
         WHERE w.prev_share >= 0.85 AND w.share < 0.85
         ORDER BY w.mid DESC
         LIMIT 1
    )
    SELECT COALESCE((SELECT z FROM cal), (SELECT z FROM stated), round((SELECT z FROM crossing), 4)),
           CASE WHEN EXISTS (SELECT 1 FROM cal)      THEN 'calibration'
                WHEN EXISTS (SELECT 1 FROM stated)   THEN 'stated_level'
                WHEN EXISTS (SELECT 1 FROM crossing) THEN 'uvk_crossing'
                ELSE 'none' END;
$function$;

REVOKE ALL ON FUNCTION public.selection_vocab_ability(uuid, smallint, timestamptz) FROM PUBLIC, anon, authenticated;
GRANT EXECUTE ON FUNCTION public.selection_vocab_ability(uuid, smallint, timestamptz) TO service_role;

CREATE OR REPLACE FUNCTION public.recommended_tests_ranked(p_user_id uuid, p_language_id smallint, p_topic_recency_days smallint, p_vocab_weight numeric, p_as_of timestamp with time zone DEFAULT NULL::timestamp with time zone)
 RETURNS TABLE(test_id uuid, slug text, test_type text, title text, difficulty_level integer, elo_rating integer, elo_diff integer, tier text, rank_in_type bigint, score numeric, unknown_share numeric, vocab_penalty numeric, vocab_neutral boolean, over_ceiling boolean, n_senses integer, n_resolved integer, ability_zipf numeric, ability_source text)
 LANGUAGE plpgsql
 STABLE SECURITY DEFINER
 SET search_path TO 'public'
AS $function$
DECLARE
    v_user_tier_code text;
    v_is_premium     boolean;
    v_as_of          timestamptz := COALESCE(p_as_of, now());
    v_w_elo          numeric;
    v_u_star         numeric;
    v_u_tol          numeric;
    v_ceiling        integer;
    v_combine        text;
    v_ability        numeric;
    v_source         text;
    v_learner_tier   integer;
BEGIN
    SELECT st.tier_code INTO v_user_tier_code
      FROM users u
      JOIN dim_subscription_tiers st ON u.subscription_tier_id = st.id
     WHERE u.id = p_user_id;
    v_is_premium := (v_user_tier_code NOT ILIKE '%free%');

    -- TASK-780: combine_mode joins the numeric knobs in the same single read.
    -- A missing row, a NULL value_text or anything other than 'product' is 'sum'
    -- — the mode cannot be switched on by absence.
    SELECT COALESCE(max(s.value) FILTER (WHERE s.key = 'elo_weight'),          1.0),
           COALESCE(max(s.value) FILTER (WHERE s.key = 'unknown_target'),      0.15),
           COALESCE(max(s.value) FILTER (WHERE s.key = 'unknown_tolerance'),   0.10),
           COALESCE(max(s.value) FILTER (WHERE s.key = 'tier_ceiling_offset'), 2)::integer,
           COALESCE(max(s.value_text) FILTER (WHERE s.key = 'combine_mode'),   'sum')
      INTO v_w_elo, v_u_star, v_u_tol, v_ceiling, v_combine
      FROM selection_tuning s;

    SELECT a.ability_zipf, a.ability_source INTO v_ability, v_source
      FROM selection_vocab_ability(p_user_id, p_language_id, p_as_of) a;

    -- §4 safety rail: only with a calibration row or a stated level (ADR-094), and only in the vocabulary
    -- arm. The learner's tier is the highest whose initial_elo their calibrated
    -- ELO reaches.
    IF v_source IN ('calibration', 'stated_level') AND p_vocab_weight > 0 THEN
        SELECT COALESCE(max(ct.id), 1) INTO v_learner_tier
          FROM dim_complexity_tiers ct
         WHERE ct.initial_elo <= calibration_zipf_to_elo(v_ability);
    END IF;

    RETURN QUERY
    WITH target_types AS (
        SELECT dtt.id AS type_id, dtt.type_code
          FROM dim_test_types dtt
         WHERE dtt.type_code IN ('listening', 'reading', 'dictation', 'pinyin', 'pitch_accent')
           AND dtt.is_active = true
    ),
    user_stats AS (
        SELECT tt.type_id,
               tt.type_code,
               CASE WHEN p_as_of IS NULL THEN COALESCE(usr.elo_rating, 1200)
                    ELSE COALESCE((
                        SELECT ta.user_elo_after
                          FROM test_attempts ta
                         WHERE ta.user_id = p_user_id
                           AND ta.language_id = p_language_id
                           AND ta.test_type_id = tt.type_id
                           AND ta.created_at < p_as_of
                         ORDER BY ta.created_at DESC
                         LIMIT 1), 1200)
               END AS current_elo
          FROM target_types tt
          LEFT JOIN user_skill_ratings usr
                 ON usr.user_id = p_user_id
                AND usr.language_id = p_language_id
                AND usr.test_type_id = tt.type_id
    ),
    -- The learner's uvk rows, read ONCE (§3.6), keyed by sense.
    user_uvk AS MATERIALIZED (
        SELECT k.sense_id AS u_sense_id, k.p_known::float8 AS u_p_known,
               -- an answer about the word itself (services/prestudy.py _is_tested)
               (COALESCE(k.word_test_correct, 0) + COALESCE(k.word_test_wrong, 0)
                + COALESCE(k.placement_correct, 0) + COALESCE(k.placement_wrong, 0)
                + COALESCE(k.self_report_known, 0)) > 0 AS u_tested
          FROM user_vocabulary_knowledge k
         WHERE k.user_id = p_user_id
           AND (p_as_of IS NULL OR k.created_at < p_as_of)
    ),
    test_vocab AS (
        SELECT t.id AS tv_test_id,
               count(*)::integer                AS tv_n_s,
               count(s.zipf)::integer           AS tv_n_sp,
               avg(CASE
                       WHEN s.zipf IS NULL THEN NULL                    -- out of S'
                       WHEN u.u_tested THEN u.u_p_known                 -- evidence wins
                       -- a word only met in a text may raise the prior, not lower it (ADR-094)
                       ELSE GREATEST(u.u_p_known, 1.0 / (1.0 + exp(-(1.5 * (s.zipf::float8 - v_ability::float8)
                                               + ln(0.85 / 0.15)))))    -- 0.85 at ability_zipf
                   END) AS tv_known_share
          FROM tests t
         CROSS JOIN LATERAL (
               -- vocab_zipf is kept in step with vocab_sense_ids by trg_tests_vocab_zipf
               SELECT DISTINCT x.sid, x.zipf
                 FROM unnest(t.vocab_sense_ids, t.vocab_zipf) x(sid, zipf)
                WHERE x.sid IS NOT NULL
         ) s
          LEFT JOIN user_uvk u ON u.u_sense_id = s.sid
         WHERE t.language_id = p_language_id
           AND t.is_active = true
         GROUP BY t.id
    ),
    all_candidates AS (
        SELECT t.id AS c_test_id,
               t.slug::text AS c_slug,
               us.type_code::text AS c_test_type,
               t.title::text AS c_title,
               t.difficulty AS c_difficulty_level,
               tsr.elo_rating AS c_elo_rating,
               ABS(tsr.elo_rating - us.current_elo) AS c_elo_diff,
               t.tier::text AS c_tier,
               tv.tv_n_s AS c_n_s,
               tv.tv_n_sp AS c_n_sp,
               tv.tv_known_share AS c_known_share,
               (v_ability IS NULL
                OR tv.tv_test_id IS NULL
                OR tv.tv_n_sp < 5
                OR tv.tv_n_sp::numeric / tv.tv_n_s < 0.5) AS c_neutral,
               (v_learner_tier IS NOT NULL
                AND ct.id IS NOT NULL
                AND ct.id > v_learner_tier + v_ceiling) AS c_over_ceiling
          FROM user_stats us
          JOIN test_skill_ratings tsr ON tsr.test_type_id = us.type_id
          JOIN tests t ON t.id = tsr.test_id
          LEFT JOIN test_vocab tv ON tv.tv_test_id = t.id
          LEFT JOIN dim_complexity_tiers ct
                 ON t.difficulty BETWEEN ct.difficulty_min AND ct.difficulty_max
         WHERE t.language_id = p_language_id
           AND t.is_active = true
           AND (p_as_of IS NULL OR t.created_at <= p_as_of)
           AND (
               t.tier = 'free-tier'
               OR (t.tier != 'free-tier' AND v_is_premium)
           )
           AND NOT EXISTS (
               SELECT 1 FROM test_attempts ta
                WHERE ta.user_id = p_user_id
                  AND ta.test_id = t.id
                  AND ta.test_type_id = us.type_id
                  AND (p_as_of IS NULL OR ta.created_at < p_as_of)
           )
           AND NOT EXISTS (
               SELECT 1 FROM test_attempts ta2
                 JOIN tests t2 ON t2.id = ta2.test_id
                WHERE ta2.user_id = p_user_id
                  AND t2.topic_id = t.topic_id
                  AND ta2.created_at >= v_as_of - (p_topic_recency_days || ' days')::interval
                  AND (p_as_of IS NULL OR ta2.created_at < p_as_of)
           )
           AND (
               us.type_code <> 'dictation'
               OR t.transcript IS NULL
               OR t.transcript_words
                  <= public.dictation_max_words(t.difficulty)
           )
    ),
    penalised AS (
        SELECT ac.*,
               CASE WHEN ac.c_neutral THEN NULL
                    ELSE abs((1 - ac.c_known_share::numeric) - v_u_star) / v_u_tol
               END AS c_raw_penalty
          FROM all_candidates ac
    ),
    cohort AS (
        -- "No opinion" = the median penalty of this (user, type) candidate set.
        -- TASK-780: computed on the RAW penalty, before the combination, so a
        -- neutral candidate carries the identical penalty in both modes.
        SELECT p.c_test_type AS co_type,
               percentile_cont(0.5) WITHIN GROUP (ORDER BY p.c_raw_penalty)::numeric AS co_median
          FROM penalised p
         WHERE p.c_raw_penalty IS NOT NULL
         GROUP BY p.c_test_type
    ),
    scored AS (
        -- TASK-780. ELSE is the TASK-748 expression VERBATIM: at combine_mode =
        -- 'sum' this function is output-identical to the pre-TASK-780 one.
        -- 'product' adds the cross term (1+e)(1+v) = 1 + e + v + e·v, so missing
        -- on both axes costs more than missing the same total on one. The 1 +
        -- shift is load-bearing: a bare e·v would rank a 90%-unknown test with a
        -- perfect ELO match FIRST, at score 0.
        SELECT p.*,
               COALESCE(p.c_raw_penalty, co.co_median, 0) AS c_penalty,
               CASE WHEN v_combine = 'product'
                    THEN (1 + v_w_elo * p.c_elo_diff / 400.0)
                       * (1 + p_vocab_weight * COALESCE(p.c_raw_penalty, co.co_median, 0))
                    ELSE v_w_elo * p.c_elo_diff / 400.0
                           + p_vocab_weight * COALESCE(p.c_raw_penalty, co.co_median, 0)
               END AS c_score
          FROM penalised p
          LEFT JOIN cohort co ON co.co_type = p.c_test_type
    ),
    ranked AS (
        SELECT s.*,
               ROW_NUMBER() OVER (
                   PARTITION BY s.c_test_type
                   ORDER BY s.c_over_ceiling, s.c_score, s.c_elo_diff, s.c_test_id
               ) AS c_rank
          FROM scored s
    ),
    deduplicated AS (
        SELECT DISTINCT ON (r.c_test_id, r.c_test_type) r.*
          FROM ranked r
         ORDER BY r.c_test_id, r.c_test_type, r.c_rank
    )
    SELECT d.c_test_id, d.c_slug, d.c_test_type, d.c_title,
           d.c_difficulty_level, d.c_elo_rating, d.c_elo_diff, d.c_tier,
           d.c_rank,
           round(d.c_score, 6),
           round((1 - d.c_known_share)::numeric, 4),
           round(d.c_penalty, 6),
           d.c_neutral,
           d.c_over_ceiling,
           d.c_n_s,
           d.c_n_sp,
           v_ability,
           v_source
      FROM deduplicated d
     ORDER BY d.c_test_type, d.c_rank;
END;
$function$;

REVOKE ALL ON FUNCTION public.recommended_tests_ranked(uuid, smallint, smallint, numeric, timestamptz) FROM PUBLIC, anon, authenticated;
GRANT EXECUTE ON FUNCTION public.recommended_tests_ranked(uuid, smallint, smallint, numeric, timestamptz) TO service_role;

CREATE OR REPLACE FUNCTION public.prestudy_plan_inputs(p_user_id uuid, p_language_id smallint, p_test_ids uuid[])
 RETURNS jsonb
 LANGUAGE sql
 STABLE
 SET search_path TO 'public', 'pg_temp'
AS $function$
    WITH t AS (
        SELECT id, vocab_sense_ids FROM public.tests WHERE id = ANY (p_test_ids)
    ), ids AS (
        SELECT DISTINCT s AS sense_id
          FROM t, unnest(coalesce(t.vocab_sense_ids, '{}'::integer[])) AS s
         WHERE s IS NOT NULL
    ), k AS (
        SELECT uvk.sense_id, uvk.p_known, uvk.status, uvk.evidence_count,
               -- an answer about the word itself (services/prestudy.py _is_tested)
               (COALESCE(uvk.word_test_correct, 0) + COALESCE(uvk.word_test_wrong, 0)
                + COALESCE(uvk.placement_correct, 0) + COALESCE(uvk.placement_wrong, 0)
                + COALESCE(uvk.self_report_known, 0)) > 0 AS tested
          FROM public.user_vocabulary_knowledge uvk
          JOIN ids ON ids.sense_id = uvk.sense_id
         WHERE uvk.user_id = p_user_id
    ), f AS (
        SELECT ws.id, v.frequency_rank
          FROM public.dim_word_senses ws
          LEFT JOIN public.dim_vocabulary v ON v.id = ws.vocab_id
         WHERE ws.id IN (SELECT sense_id FROM ids)
           AND ws.id NOT IN (SELECT sense_id FROM k WHERE k.tested)
    )
    SELECT jsonb_build_object(
        'tests', coalesce((SELECT jsonb_agg(jsonb_build_object(
                     'id', t.id, 'vocab_sense_ids', to_jsonb(t.vocab_sense_ids))) FROM t), '[]'::jsonb),
        'knowledge', coalesce((SELECT jsonb_agg(jsonb_build_object(
                     'sense_id', k.sense_id, 'p_known', k.p_known,
                     'status', k.status, 'evidence_count', k.evidence_count,
                     'tested', k.tested)) FROM k), '[]'::jsonb),
        'freq', coalesce((SELECT jsonb_agg(jsonb_build_object(
                     'id', f.id, 'frequency_rank', f.frequency_rank)) FROM f), '[]'::jsonb),
        'ability_zipf', (SELECT ucs.ability_zipf FROM public.user_calibration_state ucs
                          WHERE ucs.user_id = p_user_id AND ucs.language_id = p_language_id
                            AND ucs.mode = 'definition'
                          LIMIT 1),
        'stated_level', (SELECT p.stated_level FROM public.user_study_plans p
                          WHERE p.user_id = p_user_id AND p.language_id = p_language_id),
        'with_exercises', coalesce((SELECT jsonb_agg(DISTINCT e.word_sense_id)
                                      FROM public.exercises e
                                     WHERE e.is_active
                                       AND e.word_sense_id IN (SELECT sense_id FROM ids)), '[]'::jsonb))
$function$;

REVOKE ALL ON FUNCTION public.prestudy_plan_inputs(uuid, smallint, uuid[]) FROM PUBLIC, anon, authenticated;
GRANT EXECUTE ON FUNCTION public.prestudy_plan_inputs(uuid, smallint, uuid[]) TO service_role;

CREATE OR REPLACE FUNCTION public.apply_calibration_to_skill_ratings(
    p_user_id     uuid,
    p_language_id smallint)
RETURNS jsonb
LANGUAGE plpgsql
SECURITY DEFINER
SET search_path TO 'public'
AS $function$
DECLARE
    c_min_items    constant integer  := 20;
    c_max_se       constant numeric  := 0.75;
    c_stale        constant interval := interval '90 days';
    c_session_gap  constant interval := interval '1 hour';
    c_rate_limit   constant interval := interval '7 days';
    c_seed_below   constant integer  := 5;
    c_deadband     constant integer  := 200;
    c_damp         constant numeric  := 0.25;
    c_cap          constant numeric  := 150;
    c_floor        constant integer  := 875;
    c_ceiling      constant integer  := 1925;

    v_has_state    boolean;
    v_zipf         numeric;
    v_se           numeric;
    v_items        integer;
    v_last_run     timestamptz;
    v_seed         integer;
    v_in_session   boolean;

    v_type         record;
    v_has_usr      boolean;
    v_elo_before   integer;
    v_tests        integer;
    v_diff         integer;
    v_new          integer;
    v_source       text;
    v_reason       text;
    v_decisions    jsonb := '[]'::jsonb;
BEGIN
    IF auth.uid() IS NULL THEN
        IF COALESCE(auth.role(), '') <> 'service_role' THEN
            RAISE EXCEPTION 'Unauthorized: no authenticated user';
        END IF;
    ELSIF p_user_id <> auth.uid() THEN
        RAISE EXCEPTION 'Unauthorized: Cannot adjust ratings for another user';
    END IF;

    PERFORM pg_advisory_xact_lock(
        hashtextextended('apply_calibration_to_skill_ratings:' || p_user_id::text
                         || ':' || p_language_id::text, 0));

    SELECT ucs.ability_zipf, ucs.ability_se, ucs.items_answered, ucs.last_run_at
      INTO v_zipf, v_se, v_items, v_last_run
      FROM user_calibration_state ucs
     WHERE ucs.user_id = p_user_id
       AND ucs.language_id = p_language_id
       AND ucs.mode = 'definition';
    v_has_state := FOUND;

    IF v_has_state AND v_zipf IS NOT NULL THEN
        v_seed := calibration_zipf_to_elo(v_zipf);   -- + type_offset, 0 in v1
    END IF;

    v_in_session := EXISTS (
        SELECT 1 FROM test_attempts ta
         WHERE ta.user_id = p_user_id
           AND ta.language_id = p_language_id
           AND ta.created_at > now() - c_session_gap);

    FOR v_type IN
        SELECT dtt.id, dtt.type_code
          FROM dim_test_types dtt
         WHERE dtt.type_code IN ('reading', 'listening', 'dictation', 'pitch_accent')
           AND dtt.is_active = true
           AND EXISTS (SELECT 1 FROM test_skill_ratings tsr
                         JOIN tests t ON t.id = tsr.test_id
                        WHERE tsr.test_type_id = dtt.id
                          AND t.language_id = p_language_id
                          AND t.is_active = true)
         ORDER BY dtt.id
    LOOP
        SELECT usr.elo_rating, usr.tests_taken
          INTO v_elo_before, v_tests
          FROM user_skill_ratings usr
         WHERE usr.user_id = p_user_id
           AND usr.language_id = p_language_id
           AND usr.test_type_id = v_type.id
         ORDER BY usr.updated_at DESC NULLS LAST
         LIMIT 1;
        v_has_usr := FOUND;
        IF NOT v_has_usr THEN
            v_elo_before := NULL;
            v_tests := 0;
        END IF;

        v_source := 'skipped';
        v_new := v_elo_before;
        v_reason := NULL;

        IF NOT v_has_state OR v_zipf IS NULL THEN
            v_reason := 'G1_no_state';
        ELSIF v_items < c_min_items THEN
            v_reason := 'G2_low_items';
        ELSIF v_se IS NULL OR v_se > c_max_se THEN
            v_reason := 'G3_high_se';
        ELSIF v_last_run < now() - c_stale THEN
            v_reason := 'G4_stale';
        ELSIF v_in_session THEN
            v_reason := 'G5_in_session';
        ELSIF EXISTS (
            SELECT 1 FROM user_skill_rating_adjustments a
             WHERE a.user_id = p_user_id
               AND a.language_id = p_language_id
               AND a.test_type_id = v_type.id
               AND a.source NOT IN ('skipped', 'stated_level_seed')   -- ADR-094
               AND a.created_at > now() - c_rate_limit) THEN
            v_reason := 'G6_rate_limit';
        ELSIF v_tests < c_seed_below THEN
            v_source := 'calibration_seed';
            v_reason := 'seed_tests_taken_lt_5';
            v_new := GREATEST(c_floor, LEAST(c_ceiling, v_seed));
        ELSE
            v_diff := v_seed - v_elo_before;
            IF abs(v_diff) > c_deadband THEN
                v_source := 'calibration_correct';
                v_reason := 'correct_outside_deadband';
                v_new := GREATEST(c_floor, LEAST(c_ceiling,
                            round(v_elo_before
                                  + sign(v_diff) * LEAST(c_damp * abs(v_diff), c_cap))::integer));
            ELSE
                v_reason := 'within_deadband';
            END IF;
        END IF;

        IF v_source <> 'skipped' THEN
            IF v_has_usr THEN
                UPDATE user_skill_ratings
                   SET elo_rating = v_new, updated_at = now()
                 WHERE user_id = p_user_id
                   AND language_id = p_language_id
                   AND test_type_id = v_type.id;
            ELSE
                INSERT INTO user_skill_ratings (user_id, language_id, test_type_id, elo_rating, tests_taken)
                VALUES (p_user_id, p_language_id, v_type.id, v_new, 0)
                -- a submission created the row since the read above: do what the
                -- v_has_usr branch does (unique index, skill_ratings_natural_key_unique.sql).
                ON CONFLICT (user_id, language_id, test_type_id)
                DO UPDATE SET elo_rating = EXCLUDED.elo_rating, updated_at = now();
            END IF;
        END IF;

        INSERT INTO user_skill_rating_adjustments (
            user_id, language_id, test_type_id, source, elo_before, elo_after,
            ability_zipf, ability_se, seed_elo_computed, tests_taken_at_write, reason)
        VALUES (
            p_user_id, p_language_id, v_type.id, v_source, v_elo_before, v_new,
            v_zipf, v_se, v_seed, v_tests, v_reason);

        v_decisions := v_decisions || jsonb_build_object(
            'test_type',   v_type.type_code,
            'source',      v_source,
            'reason',      v_reason,
            'elo_before',  v_elo_before,
            'elo_after',   v_new,
            'seed_elo',    v_seed,
            'tests_taken', v_tests);
    END LOOP;

    RETURN jsonb_build_object(
        'user_id',      p_user_id,
        'language_id',  p_language_id,
        'ability_zipf', v_zipf,
        'ability_se',   v_se,
        'decisions',    v_decisions);
END;
$function$;

REVOKE ALL ON FUNCTION public.apply_calibration_to_skill_ratings(uuid, smallint) FROM PUBLIC, anon, authenticated;
GRANT EXECUTE ON FUNCTION public.apply_calibration_to_skill_ratings(uuid, smallint) TO service_role;

CREATE OR REPLACE FUNCTION public.seed_skill_ratings_from_stated_level(
    p_user_id uuid, p_language_id smallint)
RETURNS integer
LANGUAGE plpgsql
SECURITY DEFINER
SET search_path = public, pg_temp
AS $function$
DECLARE
    v_zipf    numeric;
    v_source  text;
    v_elo     integer;
    v_type    record;
    v_n       integer := 0;
BEGIN
    -- The lock of apply_calibration_to_skill_ratings: the two never interleave.
    PERFORM pg_advisory_xact_lock(
        hashtextextended('apply_calibration_to_skill_ratings:' || p_user_id::text
                         || ':' || p_language_id::text, 0));

    SELECT a.ability_zipf, a.ability_source INTO v_zipf, v_source
      FROM selection_vocab_ability(p_user_id, p_language_id) a;
    IF v_source IS DISTINCT FROM 'stated_level' THEN
        RETURN 0;
    END IF;
    v_elo := calibration_zipf_to_elo(v_zipf);

    FOR v_type IN
        -- the types apply_calibration_to_skill_ratings rates
        SELECT dtt.id, usr.elo_rating
          FROM dim_test_types dtt
          LEFT JOIN user_skill_ratings usr
                 ON usr.user_id = p_user_id
                AND usr.language_id = p_language_id
                AND usr.test_type_id = dtt.id
         WHERE dtt.type_code IN ('reading', 'listening', 'dictation', 'pitch_accent')
           AND dtt.is_active = true
           AND COALESCE(usr.tests_taken, 0) = 0
           AND usr.elo_rating IS DISTINCT FROM v_elo
           AND EXISTS (SELECT 1 FROM test_skill_ratings tsr
                         JOIN tests t ON t.id = tsr.test_id
                        WHERE tsr.test_type_id = dtt.id
                          AND t.language_id = p_language_id
                          AND t.is_active = true)
    LOOP
        INSERT INTO user_skill_ratings AS r (user_id, language_id, test_type_id, elo_rating, tests_taken)
        VALUES (p_user_id, p_language_id, v_type.id, v_elo, 0)
        ON CONFLICT (user_id, language_id, test_type_id)
        DO UPDATE SET elo_rating = EXCLUDED.elo_rating, updated_at = now()
            WHERE r.tests_taken = 0;
        IF FOUND THEN
            INSERT INTO user_skill_rating_adjustments (
                user_id, language_id, test_type_id, source, elo_before, elo_after,
                ability_zipf, ability_se, seed_elo_computed, tests_taken_at_write, reason)
            VALUES (
                p_user_id, p_language_id, v_type.id, 'stated_level_seed', v_type.elo_rating, v_elo,
                v_zipf, NULL, v_elo, 0, 'stated_level');
            v_n := v_n + 1;
        END IF;
    END LOOP;
    RETURN v_n;
END;
$function$;

REVOKE ALL ON FUNCTION public.seed_skill_ratings_from_stated_level(uuid, smallint) FROM PUBLIC, anon, authenticated;
GRANT EXECUTE ON FUNCTION public.seed_skill_ratings_from_stated_level(uuid, smallint) TO service_role;

COMMIT;
