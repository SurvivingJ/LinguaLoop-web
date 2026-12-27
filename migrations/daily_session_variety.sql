-- ==========================================================================
-- daily_session_variety.sql - the day stays inside its minutes and rotates through every kind (ADR-093)
-- Date: 2026-12-26. Applied live 2026-12-27. The app works with either body, so it can be applied before or
-- after the deploy.
--
-- build_daily_session (body with daily_new_word_reserve.sql, which is live):
--   * tests and surfaces are placed in rounds, the kind done longest ago first, instead of all
--     slots of the shortest kind first (two tone tests and no reading on a first day);
--   * tests no longer run up to 50% over their minutes; only the day's first test may run over,
--     by at most 15% of the day;
--   * a retry and a word-upload test are placed inside the minutes instead of on top of them;
--   * a retry is only taken from tests that are still active (a switched-off one opened as "not found");
--   * test_ids are stored in the order they were placed.
-- Days already built are not changed. Rollback: daily_session_variety_rollback.sql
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

SELECT pg_temp.patch('public.build_daily_session(uuid, smallint, date)', '42125b5514dbffda53dfcadf470e7f58', ARRAY[
    ARRAY[$e$    v_test           RECORD;
    v_spacing_cost   numeric;
$e$, $e$    v_test           RECORD;
$e$],
    ARRAY[$e$    c_gamma          constant numeric := 0.15;
$e$, $e$    c_first_test_over constant numeric := 0.15;  -- ADR-093: how far the first test may run over, as a share of the day
$e$],
    ARRAY[$e$    v_upper_cap_test      := v_test_budget * 1.5;
$e$, $e$    -- Tests stay inside their share of the day (ADR-093). Only the day's first test may run a
    -- little over it, so that a short day can still hold a reading or a dictation.
    v_upper_cap_test      := v_test_budget + c_first_test_over * v_today_budget;
$e$],
    ARRAY[$e$    DROP TABLE IF EXISTS pg_temp.last3_skills;
    CREATE TEMP TABLE pg_temp.last3_skills (
        skill text NOT NULL
    ) ON COMMIT DROP;

    INSERT INTO pg_temp.last3_skills (skill)
    SELECT dtt.type_code
    FROM public.test_attempts ta
    JOIN public.dim_test_types dtt ON dtt.id = ta.test_type_id
    WHERE ta.user_id = p_user_id
      AND ta.language_id = p_language_id
      AND ta.created_at >= (p_date - 3)::timestamptz
      AND ta.created_at <  (p_date)::timestamptz;
$e$, $e$    -- When the learner last did each kind of work before today: what has waited longest comes
    -- first (ADR-093). Attempts, not plans, so a kind that was planned and skipped comes back.
    DROP TABLE IF EXISTS pg_temp.last_done;
    CREATE TEMP TABLE pg_temp.last_done (
        skill text PRIMARY KEY,
        at    timestamptz NOT NULL
    ) ON COMMIT DROP;

    INSERT INTO pg_temp.last_done (skill, at)
    SELECT dtt.type_code, MAX(ta.created_at)
    FROM public.test_attempts ta
    JOIN public.dim_test_types dtt ON dtt.id = ta.test_type_id
    WHERE ta.user_id = p_user_id
      AND ta.language_id = p_language_id
      AND ta.created_at < v_local_midnight
    GROUP BY dtt.type_code
    UNION ALL
    SELECT 'dual_translation', MAX(ds.created_at)
    FROM public.dt_submission ds
    JOIN public.dt_passage dp ON dp.id = ds.passage_id
    WHERE ds.user_id = p_user_id
      AND dp.l2_language_id = p_language_id
      AND ds.created_at < v_local_midnight
    HAVING COUNT(*) > 0;
$e$],
    ARRAY[$e$    CREATE TEMP TABLE pg_temp.skill_counts (
        skill text PRIMARY KEY,
        count int NOT NULL
$e$, $e$    CREATE TEMP TABLE pg_temp.skill_counts (
        skill text PRIMARY KEY,
        count int NOT NULL,
        ord   serial               -- order of placement
$e$],
    ARRAY[$e$        count int NOT NULL
    ) ON COMMIT DROP;

    -- TASK-732: test/surface candidates now rank ONLY against each other,
    -- bounded by v_test_budget/v_upper_cap_test instead of the shared
    -- v_today_budget/v_upper_cap. Ordering and spacing-cost logic unchanged.
    FOR v_cand IN
        SELECT * FROM pg_temp.candidates
        WHERE kind IN ('test', 'surface')
        ORDER BY per_min_value DESC, seq
    LOOP
        EXIT WHEN v_used_min_test >= v_test_budget;
        CONTINUE WHEN v_used_min_test + v_cand.mins > v_upper_cap_test;

        v_spacing_cost := 0;
        IF NOT (v_cand.skill = ANY(v_skills_today)) THEN
            SELECT c_gamma
                 * COALESCE((SELECT COUNT(*)::numeric FROM pg_temp.last3_skills
                             WHERE skill = v_cand.skill), 0)
                 / 3.0
              INTO v_spacing_cost;

            IF v_spacing_cost > (v_cand.per_min_value * v_cand.mins) THEN
                CONTINUE;
            END IF;
        END IF;

        IF v_cand.kind = 'test' THEN
            IF NOT (v_cand.skill = ANY(v_skills_today)) THEN
                v_skills_today := array_append(v_skills_today, v_cand.skill);
            END IF;
            -- Record the budgeted slot for this skill in-pass (formerly a second,
            -- byte-identical loop over the same candidate order — F12).
            INSERT INTO pg_temp.skill_counts (skill, count) VALUES (v_cand.skill, 1)
            ON CONFLICT (skill) DO UPDATE SET count = pg_temp.skill_counts.count + 1;
        ELSE -- 'surface'
            IF NOT (v_cand.skill = ANY(v_skills_today)) THEN
                v_skills_today := array_append(v_skills_today, v_cand.skill);
            END IF;
            INSERT INTO pg_temp.surface_budget (skill, count) VALUES (v_cand.skill, 1)
            ON CONFLICT (skill) DO UPDATE SET count = pg_temp.surface_budget.count + 1;
        END IF;
        v_used_min_test := v_used_min_test + v_cand.mins;
        v_objective      := v_objective + (v_cand.per_min_value * v_cand.mins)
                                         - v_spacing_cost;
    END LOOP;

    -- session-budget: the TASK-732 practice greedy loop is deleted (see the direct
    -- assignment above). The practice minutes are v_maint_min + v_acq_min.
    v_used_min_practice := v_maint_min + v_acq_min;
    v_used_min := v_used_min_test + v_used_min_practice;

$e$, $e$        count int NOT NULL
    ) ON COMMIT DROP;

$e$],
    ARRAY[$e$    CREATE TEMP TABLE pg_temp.chosen_tests (
$e$, $e$    CREATE TEMP TABLE pg_temp.chosen_tests (
        ord                 serial,          -- order of placement
$e$],
    ARRAY[$e$    -- original_percentage and is_completed=true, and its skill's budgeted count is
    -- decremented so only the still-incomplete slots get re-resolved below
    -- (retained-completed + fresh == today's budget, so used_minutes stays sane).
$e$, $e$    -- original_percentage and is_completed=true. Its minutes are taken from today's
    -- test budget first, so only what is left is filled below.
$e$],
    ARRAY[$e$            -- Free one budgeted 'new' slot per retained completed slot of its skill
            -- (when that skill is budgeted today), keeping the day at ~budget.
            UPDATE pg_temp.skill_counts sc
               SET count = sc.count - retained.n
            FROM (
                SELECT skill, COUNT(*) AS n
                FROM pg_temp.chosen_tests
                WHERE is_completed
                GROUP BY skill
            ) retained
            WHERE retained.skill = sc.skill;
            DELETE FROM pg_temp.skill_counts WHERE count <= 0;
$e$, $e$            SELECT COALESCE(SUM(public.test_time_estimate(
                       ct.skill, CASE WHEN ct.skill = 'dictation' THEN t.difficulty END)), 0)
              INTO v_used_min_test
            FROM pg_temp.chosen_tests ct
            LEFT JOIN public.tests t ON t.id = ct.test_id;
$e$],
    ARRAY[$e$    -- sub-70% latest attempt older than the 24h cooldown. Runs BEFORE hydration
    -- so decrementing skill_counts frees one budgeted 'new' slot of the retry's
    -- skill (when that skill is budgeted today), keeping used_minutes ~constant.
    -- Additive (+1 over budget) only when the skill isn't budgeted today.
$e$, $e$    -- sub-70% latest attempt older than the 24h cooldown. It is placed before the new
    -- slots, inside the test budget, and counts as today's test of its skill. A retry that
    -- takes most of the day's test time comes at most every second day, so new tests still
    -- get their turn (ADR-093).
$e$],
    ARRAY[$e$        v_retry_pct       numeric;
    BEGIN
$e$, $e$        v_retry_pct       numeric;
        v_retry_min       numeric;
    BEGIN
$e$],
    ARRAY[$e$        SELECT latest.test_id, dtt.type_code, latest.percentage
          INTO v_retry_test_id, v_retry_skill, v_retry_pct
$e$, $e$        SELECT latest.test_id, dtt.type_code, latest.percentage, est.mins
          INTO v_retry_test_id, v_retry_skill, v_retry_pct, v_retry_min
$e$],
    ARRAY[$e$        JOIN public.dim_test_types dtt ON dtt.id = latest.test_type_id
        WHERE latest.percentage IS NOT NULL
$e$, $e$        JOIN public.dim_test_types dtt ON dtt.id = latest.test_type_id
        CROSS JOIN LATERAL (
            SELECT public.test_time_estimate(dtt.type_code, CASE WHEN dtt.type_code = 'dictation' THEN
                       (SELECT t.difficulty FROM public.tests t WHERE t.id = latest.test_id) END) AS mins
        ) est
        WHERE latest.percentage IS NOT NULL
          AND NOT EXISTS (SELECT 1 FROM pg_temp.chosen_tests ct WHERE ct.slot_type = 'retry')
          AND EXISTS (SELECT 1 FROM public.tests t WHERE t.id = latest.test_id AND t.is_active)
          AND v_used_min_test + est.mins
              <= CASE WHEN v_used_min_test = 0 THEN v_upper_cap_test ELSE v_test_budget END
          AND (est.mins <= v_test_budget / 2
               OR NOT EXISTS (
                   SELECT 1 FROM public.daily_test_loads y,
                        LATERAL jsonb_array_elements(y.test_ids) AS slot
                   WHERE y.user_id = p_user_id
                     AND y.language_id = p_language_id
                     AND y.load_date = p_date - 1
                     AND slot->>'slot_type' = 'retry'))
$e$],
    ARRAY[$e$            -- Free one budgeted 'new' slot of this skill if it is budgeted today.
            UPDATE pg_temp.skill_counts
               SET count = count - 1
             WHERE skill = v_retry_skill AND count > 0;
            DELETE FROM pg_temp.skill_counts WHERE count <= 0;

$e$, $e$            v_used_min_test := v_used_min_test + v_retry_min;
$e$],
    ARRAY[$e$    -- chosen_tests (TASK-705 carry-over + retry), decrements skill_counts to
    -- borrow a budgeted 'new' slot of the matched test's skill when that
    -- skill is budgeted today (additive [+1 over budget] otherwise). Runs
    -- BEFORE hydration for the same reason retry does: so the borrow is
    -- visible to the skill_counts the hydration loop below consumes.
$e$, $e$    -- chosen_tests (TASK-705 carry-over + retry), placed before the new slots
    -- and only when it fits the test budget; otherwise it waits for another day.
$e$],
    ARRAY[$e$    -- On a hit: borrow/extend the budget exactly like retry, insert the
    -- chosen_tests row$e$, $e$    -- On a hit: insert the chosen_tests row$e$],
    ARRAY[$e$        v_wordup_skill        text;
$e$, $e$        v_wordup_skill        text;
        v_wordup_min          numeric;
$e$],
    ARRAY[$e$        SELECT wl.id, wl.last_matched_test_id, dtt.type_code
          INTO v_wordup_watchlist_id, v_wordup_test_id, v_wordup_skill
$e$, $e$        SELECT wl.id, wl.last_matched_test_id, dtt.type_code, est.mins
          INTO v_wordup_watchlist_id, v_wordup_test_id, v_wordup_skill, v_wordup_min
$e$],
    ARRAY[$e$              AND usr.test_type_id = tsr.test_type_id
        WHERE wl.user_id = p_user_id
$e$, $e$              AND usr.test_type_id = tsr.test_type_id
        CROSS JOIN LATERAL (
            SELECT public.test_time_estimate(
                dtt.type_code, CASE WHEN dtt.type_code = 'dictation' THEN t.difficulty END) AS mins
        ) est
        WHERE wl.user_id = p_user_id
          AND v_used_min_test + est.mins
              <= CASE WHEN v_used_min_test = 0 THEN v_upper_cap_test ELSE v_test_budget END
$e$],
    ARRAY[$e$            -- Free one budgeted 'new' slot of this skill if it is budgeted today.
            UPDATE pg_temp.skill_counts
               SET count = count - 1
             WHERE skill = v_wordup_skill AND count > 0;
            DELETE FROM pg_temp.skill_counts WHERE count <= 0;

$e$, $e$            v_used_min_test := v_used_min_test + v_wordup_min;
$e$],
    ARRAY[$e$             WHERE id = v_wordup_watchlist_id;
        END IF;
    END;
$e$, $e$             WHERE id = v_wordup_watchlist_id;
        END IF;
    END;

    -- Fill the rest of the test budget in rounds (ADR-093): the first slot of every kind,
    -- then the second ones. Within a round the kind done longest ago comes first. No test
    -- kind comes twice while another one that has slots left this week is missing, even if a
    -- few minutes stay free: the missing one then leads tomorrow. (A kind too long for the
    -- whole day's test time does not count as missing.) Tests placed above count as their
    -- kind's slot. Due flashcards lead: they are due-driven and short.
    FOR v_cand IN
        SELECT c.kind, c.skill, c.mins, c.per_min_value, c.nth
        FROM (
            SELECT c0.*,
                   ROW_NUMBER() OVER (PARTITION BY c0.skill ORDER BY c0.seq)
                     + (SELECT COUNT(*) FROM pg_temp.chosen_tests ct WHERE ct.skill = c0.skill) AS nth,
                   COUNT(*) OVER (PARTITION BY c0.skill) AS slots_left
            FROM pg_temp.candidates c0
        ) c
        LEFT JOIN pg_temp.last_done ld ON ld.skill = c.skill
        ORDER BY (c.skill = 'flashcards') DESC, c.nth, ld.at NULLS FIRST, c.slots_left DESC, c.skill
    LOOP
        CONTINUE WHEN v_used_min_test + v_cand.mins > CASE
            WHEN v_cand.kind = 'test'
                 AND NOT EXISTS (SELECT 1 FROM pg_temp.chosen_tests)
                 AND NOT EXISTS (SELECT 1 FROM pg_temp.skill_counts)
            THEN v_upper_cap_test ELSE v_test_budget END;
        CONTINUE WHEN v_cand.kind = 'test' AND v_cand.nth > 1 AND EXISTS (
            SELECT 1 FROM pg_temp.candidates o
            WHERE o.kind = 'test' AND o.mins <= v_test_budget
              AND NOT EXISTS (SELECT 1 FROM pg_temp.skill_counts sc WHERE sc.skill = o.skill)
              AND NOT EXISTS (SELECT 1 FROM pg_temp.chosen_tests ct WHERE ct.skill = o.skill));

        IF NOT (v_cand.skill = ANY(v_skills_today)) THEN
            v_skills_today := array_append(v_skills_today, v_cand.skill);
        END IF;
        IF v_cand.kind = 'test' THEN
            INSERT INTO pg_temp.skill_counts (skill, count) VALUES (v_cand.skill, 1)
            ON CONFLICT (skill) DO UPDATE SET count = pg_temp.skill_counts.count + 1;
        ELSE -- 'surface'
            INSERT INTO pg_temp.surface_budget (skill, count) VALUES (v_cand.skill, 1)
            ON CONFLICT (skill) DO UPDATE SET count = pg_temp.surface_budget.count + 1;
        END IF;
        v_used_min_test := v_used_min_test + v_cand.mins;
        v_objective     := v_objective + (v_cand.per_min_value * v_cand.mins);
    END LOOP;

    v_used_min_practice := v_maint_min + v_acq_min;
    v_used_min := v_used_min_test + v_used_min_practice;
$e$],
    ARRAY[$e$        FROM pg_temp.skill_counts sc
    LOOP
$e$, $e$        FROM pg_temp.skill_counts sc
        ORDER BY sc.ord
    LOOP
$e$],
    ARRAY[$e$            ORDER BY skill, slot_type, test_id
        ),
        '[]'::jsonb
    )
      INTO v_test_ids
    FROM pg_temp.chosen_tests;
$e$, $e$            -- first tests of each kind first: the session drops from the end when a day is full
            ORDER BY nth, ord
        ),
        '[]'::jsonb
    )
      INTO v_test_ids
    FROM (
        SELECT ct.*, ROW_NUMBER() OVER (PARTITION BY ct.skill ORDER BY ct.ord) AS nth
        FROM pg_temp.chosen_tests ct
    ) placed;
$e$]
]);

REVOKE ALL ON FUNCTION public.build_daily_session(uuid, smallint, date) FROM PUBLIC, anon, authenticated;
GRANT EXECUTE ON FUNCTION public.build_daily_session(uuid, smallint, date) TO service_role;

COMMIT;
