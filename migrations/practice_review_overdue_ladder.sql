-- ==========================================================================
-- practice_review_overdue_ladder.sql - the review block serves overdue words (TASK-1379)
-- Date: 2026-12-23. Applied live 2026-12-23.
--
-- The review (maintenance) part of get_practice_session never served the overdue
-- ladder words the plan counts as due, and one word could fill the whole block.
--
--   * ladder_due_exercises: the overdue ladder words and the next exercises of each,
--     best first. An exercise never attempted comes first: only a first attempt moves
--     review_due_at. A word answered today waits until tomorrow.
--   * get_practice_session, maintenance: those words first (longest waiting first,
--     every word once before any word twice), then fading words, at most two
--     exercises a word. Words still on the ladder or in the new-word drill are not
--     served as fading words. The rest of the body is unchanged.
--   * practice_due_breakdown: what is due, counted by the exercise each word gets
--     next, plus due flashcards and new-word drill reviews.
-- No stored data changes. Rollback: practice_review_overdue_ladder_rollback.sql
-- ==========================================================================

BEGIN;

CREATE OR REPLACE FUNCTION public.ladder_due_exercises(
    p_user_id uuid,
    p_language_id smallint,
    p_per_word integer
)
RETURNS TABLE (
    sense_id integer, word_state text, current_ring integer, review_due_at timestamptz,
    pick integer, exercise_id uuid, exercise_type text, content_version integer,
    ladder_level integer, family text, expected_seconds integer
)
LANGUAGE sql
STABLE
SET search_path = public, pg_temp
AS $function$
    SELECT w.sense_id::integer, w.word_state::text, w.current_ring::integer, w.review_due_at,
           x.pick::integer, x.id, x.exercise_type::text, x.content_version::integer,
           x.ladder_level::integer, x.family, x.expected_seconds
    FROM public.user_word_ladder w
    CROSS JOIN LATERAL (
        SELECT c.*, row_number() OVER (
            ORDER BY
                -- Not attempted: a skill the ring asks for (at the word's step, then
                -- above it), then an earlier ring. After those, attempted ones.
                CASE WHEN c.fresh AND c.wanted AND c.ring <= w.current_ring THEN 1
                     WHEN c.fresh AND c.wanted THEN 2
                     WHEN c.fresh AND c.ring < w.current_ring THEN 3
                     WHEN c.wanted AND c.ring <= w.current_ring THEN 4
                     ELSE 5 END,
                -- weakest skill first; the id only makes the choice repeatable
                COALESCE((w.family_confidence->>c.family)::numeric, 0.10),
                md5(c.id::text)
        ) AS pick
        FROM (
            SELECT e.id, e.exercise_type, e.content_version, e.ladder_level, f.family,
                   CASE WHEN e.ladder_level <= 2 THEN 1 WHEN e.ladder_level <= 5 THEN 2
                        WHEN e.ladder_level <= 7 THEN 3 ELSE 4 END AS ring,
                   f.family = ANY (public.ladder_ring_families(
                       w.current_ring,
                       COALESCE(NULLIF(w.active_levels, '{}'), ARRAY[1,2,3,4,5,6,7,8,9]))) AS wanted,
                   NOT EXISTS (
                       SELECT 1 FROM public.exercise_attempts a
                       WHERE a.user_id = p_user_id AND a.exercise_id = e.id) AS fresh,
                   COALESCE(det.expected_seconds_p50::int, det.expected_seconds, 45) AS expected_seconds
            FROM public.exercises e
            CROSS JOIN LATERAL (SELECT public.ladder_get_family(e.ladder_level) AS family) f
            LEFT JOIN public.dim_exercise_types det ON det.type_code = e.exercise_type
            WHERE e.word_sense_id = w.sense_id
              AND e.language_id = p_language_id
              AND e.is_active
              AND e.ladder_level IS NOT NULL
        ) c
    ) x
    WHERE w.user_id = p_user_id
      AND w.word_state IN ('new','active','gated','pre_mastery','relearning')
      AND w.review_due_at <= now()
      AND x.pick <= p_per_word
      -- CURRENT_DATE is the day ladder_apply_progress counts from.
      AND NOT EXISTS (
          SELECT 1 FROM public.exercise_attempts a
          WHERE a.user_id = p_user_id AND a.sense_id = w.sense_id
            AND a.created_at >= CURRENT_DATE)
$function$;

REVOKE ALL ON FUNCTION public.ladder_due_exercises(uuid, smallint, integer) FROM PUBLIC, anon, authenticated;
GRANT EXECUTE ON FUNCTION public.ladder_due_exercises(uuid, smallint, integer) TO service_role;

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
              AND uf.sense_id NOT IN (SELECT l.sense_id FROM ladder l)),
        -- Same words as review_governor_state: sessions 2-4, restarts, overloads.
        'drill', (
            SELECT count(*) FROM public.user_word_ladder uwl
            JOIN public.dim_word_senses dws ON dws.id = uwl.sense_id
            JOIN public.dim_vocabulary  dv  ON dv.id  = dws.vocab_id
            WHERE uwl.user_id = p_user_id AND dv.language_id = p_language_id
              AND uwl.word_state = 'intro' AND uwl.intro_due_date <= p_date
              AND (uwl.intro_stage >= 2
                   OR uwl.intro_history @> '[{"event": "restart"}]'::jsonb
                   OR uwl.intro_history @> '[{"event": "overload"}]'::jsonb))
    )
$function$;

REVOKE ALL ON FUNCTION public.practice_due_breakdown(uuid, smallint, date) FROM PUBLIC, anon, authenticated;
GRANT EXECUTE ON FUNCTION public.practice_due_breakdown(uuid, smallint, date) TO service_role;

DO $patch$
DECLARE
    v_def text := replace(pg_get_functiondef(
        'public.get_practice_session(uuid, smallint, text, smallint, numeric, boolean)'::regprocedure), E'\r', '');
    v_edits text[] := ARRAY[
        -- Overdue ladder words come first
        $e$        -- ----- Maintenance candidate pool + ranking -----
        FOR v_item IN
$e$, $e$        -- ----- Overdue ladder words first: one exercise for every word, longest
        -- waiting first, then a second one. practice_due_breakdown counts the same list.
        FOR v_item IN
            SELECT d.*, uvk.p_known
            FROM public.ladder_due_exercises(p_user_id, p_language_id, 2) d
            LEFT JOIN public.user_vocabulary_knowledge uvk
                ON uvk.user_id = p_user_id AND uvk.sense_id = d.sense_id
            ORDER BY d.pick, d.review_due_at, d.sense_id
            LIMIT 60
        LOOP
            EXIT WHEN v_elapsed_seconds >= v_target_seconds;
            v_items := v_items || jsonb_build_object(
                'exercise_id',      v_item.exercise_id,
                'sense_id',         v_item.sense_id,
                'exercise_type',    v_item.exercise_type,
                'family',           v_item.family,
                'content_version',  v_item.content_version,
                'ladder_level',     v_item.ladder_level,
                'p_known',          v_item.p_known,
                'expected_seconds', v_item.expected_seconds,
                'mode',             'maintenance'
            );
            v_elapsed_seconds := v_elapsed_seconds + v_item.expected_seconds;

            -- The word's ladder test, as in the acquisition path below.
            IF v_item.pick = 1 AND v_item.word_state = 'gated'
               AND v_elapsed_seconds < v_target_seconds THEN
                v_items := v_items || jsonb_build_object(
                    'is_gate_marker',  true,
                    'gate_name',
                        CASE WHEN v_item.current_ring = 2 THEN 'gate_a'
                             WHEN v_item.current_ring = 3 THEN 'gate_b'
                             ELSE 'unknown' END,
                    'sense_id',        v_item.sense_id,
                    'expected_seconds', 180,
                    'mode',            'maintenance'
                );
                v_elapsed_seconds := v_elapsed_seconds + 180;
            ELSIF v_item.pick = 1 AND v_item.word_state = 'pre_mastery'
               AND v_elapsed_seconds < v_target_seconds THEN
                v_items := v_items || jsonb_build_object(
                    'is_stress_test_marker', true,
                    'sense_id',              v_item.sense_id,
                    'expected_seconds',      420,
                    'mode',                  'maintenance'
                );
                v_elapsed_seconds := v_elapsed_seconds + 420;
            END IF;
        END LOOP;

        -- ----- Then fading words and words with a card due soon -----
        FOR v_item IN
$e$,
        -- Fading words: not those with their own dates
        $e$                            fc.stability, uvk.evidence_count
                         ) < uvk.p_known - 0.05
                  )
            ),
            top_senses$e$, $e$                            fc.stability, uvk.evidence_count
                         ) < uvk.p_known - 0.05
                  )
                  -- The ladder and the new-word drill keep their own dates.
                  AND NOT EXISTS (
                      SELECT 1 FROM public.user_word_ladder l
                      WHERE l.user_id = p_user_id AND l.sense_id = uvk.sense_id
                        AND l.word_state <> 'mastered'
                  )
            ),
            top_senses$e$,
        -- At most two exercises a word
        $e$            )
            SELECT * FROM candidates
            ORDER BY score DESC
            LIMIT 60 $e$, $e$            ),
            per_word AS (
                SELECT c.*, row_number() OVER (
                    PARTITION BY c.sense_id ORDER BY c.score DESC, c.exercise_id) AS pick
                FROM candidates c
            )
            SELECT * FROM per_word
            WHERE pick <= 2
            ORDER BY pick, score DESC, sense_id
            LIMIT 60 $e$,
        -- The item limit counts both parts
        $e$LIMIT 60                    -- enough to cover 60×30s = 30 min budget
        LOOP
            EXIT WHEN v_elapsed_seconds >= v_target_seconds;
$e$, $e$LIMIT 60                    -- enough to cover 60×30s = 30 min budget
        LOOP
            EXIT WHEN v_elapsed_seconds >= v_target_seconds
                   OR jsonb_array_length(v_items) >= 60;
$e$,
        -- The new-words part does not repeat a word
        $e$                      AND e.ladder_level IS NOT NULL
                  )
                ORDER BY priority DESC,$e$, $e$                      AND e.ladder_level IS NOT NULL
                  )
                  -- After a dry maintenance part: not the words it already holds.
                  AND NOT v_items @> jsonb_build_array(
                      jsonb_build_object('sense_id', uwl.sense_id))
                ORDER BY priority DESC,$e$
    ];
BEGIN
    FOR i IN 1 .. array_length(v_edits, 1) BY 2 LOOP
        IF (length(v_def) - length(replace(v_def, v_edits[i], ''))) <> length(v_edits[i]) THEN
            RAISE EXCEPTION 'get_practice_session is not the body this file expects (edit %)', (i + 1) / 2;
        END IF;
        v_def := replace(v_def, v_edits[i], v_edits[i + 1]);
    END LOOP;
    EXECUTE v_def;
END $patch$;

COMMIT;
