-- ==========================================================================
-- review_due_words.sql - Today counts due words as words (TASK-1394)
-- Date: 2026-12-27. Applied live 2026-12-27, before the deploy that reads the new fields.
--
-- Today said "111 words" for 45: it showed due_items, the expected exercises, in
-- which a new-word drill word counts 3 to 7.
--   * review_governor_state: also returns due_words and overdue_words. The items,
--     minutes, threshold and level are unchanged.
--   * practice_due_breakdown: a word in the new-word drill that also has a due card
--     is counted once (as a drill word), as ladder words already are, so Practice and
--     Today show the same number.
-- No stored data changes. Rollback: review_due_words_rollback.sql
-- ==========================================================================

BEGIN;

CREATE OR REPLACE FUNCTION public.review_governor_state(p_user_id uuid, p_language_id smallint, p_date date)
 RETURNS jsonb
 LANGUAGE plpgsql
 STABLE SECURITY DEFINER
 SET search_path TO 'public', 'pg_temp'
AS $function$
DECLARE
    c_threshold_days constant numeric := 1.0;    -- Config.REVIEW_BACKLOG_THRESHOLD_DAYS
    c_floor_min      constant numeric := 3.0;    -- Config.REVIEW_ALLOWANCE_FLOOR_MIN
    v_tz           text;
    v_excluded     text[] := '{}'::text[];
    v_local_start  timestamptz;
    v_local_next   timestamptz;
    v_overdue      int := 0;
    v_due          int := 0;
    v_overdue_words int := 0;
    v_due_words    int := 0;
    v_item_sec     numeric;
    v_review_tgt   numeric;
    v_threshold    numeric;
    v_over_min     numeric;
    v_due_min      numeric;
BEGIN
    SELECT public.resolve_plan_timezone(usp.timezone),
           COALESCE(usp.excluded_modules, '{}'::text[])
      INTO v_tz, v_excluded
      FROM public.user_study_plans usp
     WHERE usp.user_id = p_user_id AND usp.language_id = p_language_id;
    v_tz := COALESCE(v_tz, 'UTC');
    v_excluded := COALESCE(v_excluded, '{}'::text[]);

    v_item_sec := public.review_item_seconds(p_user_id, p_language_id);

    IF 'practice' = ANY(v_excluded) THEN
        RETURN jsonb_build_object(
            'overdue_items', 0, 'overdue_minutes', 0,
            'due_items', 0, 'due_minutes', 0,
            'overdue_words', 0, 'due_words', 0,
            'threshold_minutes', 0, 'item_seconds', v_item_sec,
            'level', 'normal');
    END IF;

    v_local_start := p_date::timestamp AT TIME ZONE v_tz;
    v_local_next  := (p_date + 1)::timestamp AT TIME ZONE v_tz;

    WITH src AS (
        SELECT uf.sense_id, (uf.due_date < public.review_today()) AS is_overdue, 1 AS items
          FROM public.user_flashcards uf
         WHERE uf.user_id = p_user_id
           AND uf.language_id = p_language_id
           AND uf.due_date IS NOT NULL
           AND uf.due_date <= public.review_today()
        UNION ALL
        SELECT uwl.sense_id, (uwl.review_due_at < v_local_start) AS is_overdue, 1 AS items
          FROM public.user_word_ladder uwl
          JOIN public.dim_word_senses dws ON dws.id = uwl.sense_id
          JOIN public.dim_vocabulary  dv  ON dv.id  = dws.vocab_id
         WHERE uwl.user_id = p_user_id
           AND dv.language_id = p_language_id
           AND uwl.review_due_at IS NOT NULL
           AND uwl.review_due_at < v_local_next
        UNION ALL
        -- New-word drill reviews (sessions 2-4, restarts, overloads): one row
        -- per due intro word, weighted by its expected items
        -- (services/intro_drill.INTRO_STAGE_ITEMS_EST). Brand-new stage-1
        -- words are new words, not reviews, and are not counted.
        SELECT uwl.sense_id, (uwl.intro_due_date < p_date) AS is_overdue,
               CASE uwl.intro_stage WHEN 2 THEN 4 WHEN 3 THEN 3 WHEN 4 THEN 3 ELSE 7 END AS items
          FROM public.user_word_ladder uwl
          JOIN public.dim_word_senses dws ON dws.id = uwl.sense_id
          JOIN public.dim_vocabulary  dv  ON dv.id  = dws.vocab_id
         WHERE uwl.user_id = p_user_id
           AND dv.language_id = p_language_id
           AND uwl.word_state = 'intro'
           AND uwl.intro_due_date <= p_date
           AND (uwl.intro_stage >= 2
                OR uwl.intro_history @> '[{"event": "restart"}]'::jsonb
                OR uwl.intro_history @> '[{"event": "overload"}]'::jsonb)
    ), per_sense AS (
        SELECT sense_id, bool_or(is_overdue) AS is_overdue, MAX(items) AS items
          FROM src GROUP BY sense_id
    )
    SELECT COALESCE(SUM(items), 0)::int, COALESCE(SUM(items) FILTER (WHERE is_overdue), 0)::int,
           COUNT(*)::int, (COUNT(*) FILTER (WHERE is_overdue))::int
      INTO v_due, v_overdue, v_due_words, v_overdue_words
      FROM per_sense;

    SELECT wps.review_target_minutes::numeric
      INTO v_review_tgt
      FROM public.weekly_plan_states wps
     WHERE wps.user_id = p_user_id
       AND wps.language_id = p_language_id
       AND wps.week_start_date = public.week_start_for(p_date);

    v_threshold := c_threshold_days * GREATEST(c_floor_min, COALESCE(v_review_tgt, 0) / 7.0);
    v_over_min  := v_overdue * v_item_sec / 60.0;
    v_due_min   := v_due     * v_item_sec / 60.0;

    RETURN jsonb_build_object(
        'overdue_items',     v_overdue,
        'overdue_minutes',   ROUND(v_over_min, 2),
        'due_items',         v_due,
        'overdue_words',     v_overdue_words,
        'due_words',         v_due_words,
        'due_minutes',       ROUND(v_due_min, 2),
        'threshold_minutes', ROUND(v_threshold, 2),
        'item_seconds',      v_item_sec,
        'level',             public.review_governor_level(v_over_min, v_threshold));
END
$function$;

REVOKE ALL ON FUNCTION public.review_governor_state(uuid, smallint, date) FROM PUBLIC, anon, authenticated;
GRANT EXECUTE ON FUNCTION public.review_governor_state(uuid, smallint, date) TO service_role;

CREATE OR REPLACE FUNCTION public.practice_due_breakdown(
    p_user_id uuid,
    p_language_id smallint,
    p_date date
)
RETURNS jsonb
LANGUAGE sql
STABLE
SET search_path = public, pg_temp
AS $function$
    WITH ladder AS (
        SELECT * FROM public.ladder_due_exercises(p_user_id, p_language_id, 1)
    ), drill AS (
        -- Same words as review_governor_state: sessions 2-4, restarts, overloads.
        SELECT uwl.sense_id FROM public.user_word_ladder uwl
        JOIN public.dim_word_senses dws ON dws.id = uwl.sense_id
        JOIN public.dim_vocabulary  dv  ON dv.id  = dws.vocab_id
        WHERE uwl.user_id = p_user_id AND dv.language_id = p_language_id
          AND uwl.word_state = 'intro' AND uwl.intro_due_date <= p_date
          AND (uwl.intro_stage >= 2
               OR uwl.intro_history @> '[{"event": "restart"}]'::jsonb
               OR uwl.intro_history @> '[{"event": "overload"}]'::jsonb)
    )
    SELECT jsonb_build_object(
        'ladder', COALESCE((
            SELECT jsonb_agg(jsonb_build_object(
                       'ladder_level', t.ladder_level, 'exercise_type', t.exercise_type, 'words', t.words)
                   ORDER BY t.ladder_level, t.words DESC, t.exercise_type)
            FROM (SELECT ladder_level, exercise_type, count(*) AS words
                  FROM ladder GROUP BY 1, 2) t), '[]'::jsonb),
        'flashcards', (
            SELECT count(DISTINCT uf.sense_id) FROM public.user_flashcards uf
            WHERE uf.user_id = p_user_id AND uf.language_id = p_language_id
              AND uf.due_date <= public.review_today()
              AND uf.sense_id NOT IN (SELECT l.sense_id FROM ladder l)
              AND uf.sense_id NOT IN (SELECT d.sense_id FROM drill d)),
        'drill', (SELECT count(*) FROM drill)
    )
$function$;

REVOKE ALL ON FUNCTION public.practice_due_breakdown(uuid, smallint, date) FROM PUBLIC, anon, authenticated;
GRANT EXECUTE ON FUNCTION public.practice_due_breakdown(uuid, smallint, date) TO service_role;

COMMIT;
