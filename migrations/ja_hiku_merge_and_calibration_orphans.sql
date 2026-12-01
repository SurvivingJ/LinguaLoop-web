-- ja_hiku_merge_and_calibration_orphans.sql
--
-- 1. Merge 引く-他動詞 (vocab 21994) into 引く (vocab 24800). The suffix is a UniDic
--    homograph annotation (see processors/japanese.py::_strip_lemma_annotation).
--    uq_sense_def_level forbids moving senses across, so each old sense is remapped
--    to the 引く sense with the same (definition_language_id, definition_level,
--    sense_rank), learner data and references are repointed, the duplicate
--    exercises/assets are deleted, then the old vocabulary row is deleted.
-- 2. Delete calibration_response_options rows whose sense no longer exists (left
--    behind by ja_spaced_lemma_cleanup.sql).
--
-- Aborts, changing nothing, if any learner data other than flashcards, knowledge
-- rows and quiz results points at the old senses, or if a repoint would collide.

DO $mig$
DECLARE
    dry_run boolean := false;   -- true: roll back at the end and report counts
    n int;
    report text := '';
BEGIN
    CREATE TEMP TABLE _map ON COMMIT DROP AS
        SELECT o.id AS old_id, k.id AS new_id
        FROM dim_word_senses o
        JOIN dim_word_senses k
          ON k.vocab_id = 24800
         AND k.definition_language_id = o.definition_language_id
         AND k.definition_level = o.definition_level
         AND k.sense_rank = o.sense_rank
        WHERE o.vocab_id = 21994;
    SELECT count(*) INTO n FROM _map;
    report := report || format('mapped=%s ', n);
    IF n <> (SELECT count(*) FROM dim_word_senses WHERE vocab_id = 21994) OR n = 0 THEN
        RAISE EXCEPTION 'not every sense of 21994 maps onto 24800 (mapped %)', n;
    END IF;

    -- Preconditions: nothing here may be lost silently.
    IF EXISTS (SELECT 1 FROM user_word_ladder WHERE sense_id IN (SELECT old_id FROM _map))
       OR EXISTS (SELECT 1 FROM user_exercise_history WHERE sense_id IN (SELECT old_id FROM _map))
       OR EXISTS (SELECT 1 FROM exercise_attempts WHERE sense_id IN (SELECT old_id FROM _map))
       OR EXISTS (SELECT 1 FROM exercise_attempts a JOIN exercises e ON e.id = a.exercise_id
                  WHERE e.word_sense_id IN (SELECT old_id FROM _map))
       OR EXISTS (SELECT 1 FROM user_word_watchlist WHERE sense_id IN (SELECT old_id FROM _map))
       OR EXISTS (SELECT 1 FROM generation_queue WHERE sense_id IN (SELECT old_id FROM _map))
       OR EXISTS (SELECT 1 FROM word_upload_queue
                  WHERE vocab_id = 21994 OR sense_id IN (SELECT old_id FROM _map))
       OR EXISTS (SELECT 1 FROM prestudy_followups WHERE sense_id IN (SELECT old_id FROM _map))
    THEN
        RAISE EXCEPTION 'learner data points at the old 引く-他動詞 senses; aborting';
    END IF;

    -- Learner data: repoint, never overwrite.
    UPDATE user_flashcards f SET sense_id = m.new_id FROM _map m
    WHERE f.sense_id = m.old_id
      AND NOT EXISTS (SELECT 1 FROM user_flashcards x
                      WHERE x.user_id = f.user_id AND x.sense_id = m.new_id);
    GET DIAGNOSTICS n = ROW_COUNT;  report := report || format('flashcards=%s ', n);
    IF EXISTS (SELECT 1 FROM user_flashcards WHERE sense_id IN (SELECT old_id FROM _map)) THEN
        RAISE EXCEPTION 'flashcard collision on a merged sense';
    END IF;

    UPDATE user_vocabulary_knowledge k SET sense_id = m.new_id FROM _map m
    WHERE k.sense_id = m.old_id
      AND NOT EXISTS (SELECT 1 FROM user_vocabulary_knowledge x
                      WHERE x.user_id = k.user_id AND x.sense_id = m.new_id);
    GET DIAGNOSTICS n = ROW_COUNT;  report := report || format('knowledge=%s ', n);
    IF EXISTS (SELECT 1 FROM user_vocabulary_knowledge WHERE sense_id IN (SELECT old_id FROM _map)) THEN
        RAISE EXCEPTION 'knowledge-row collision on a merged sense';
    END IF;

    UPDATE word_quiz_results r SET sense_id = m.new_id FROM _map m WHERE r.sense_id = m.old_id;
    GET DIAGNOSTICS n = ROW_COUNT;  report := report || format('quiz_results=%s ', n);
    UPDATE llm_calls c SET sense_id = m.new_id FROM _map m WHERE c.sense_id = m.old_id;
    GET DIAGNOSTICS n = ROW_COUNT;  report := report || format('llm_calls=%s ', n);

    -- Calibration history keeps pointing at live rows.
    UPDATE calibration_response_options o SET sense_id = m.new_id, vocab_id = 24800
    FROM _map m WHERE o.sense_id = m.old_id;
    GET DIAGNOSTICS n = ROW_COUNT;  report := report || format('cal_options=%s ', n);
    UPDATE calibration_responses r SET chosen_sense_id = m.new_id
    FROM _map m WHERE r.chosen_sense_id = m.old_id;
    GET DIAGNOSTICS n = ROW_COUNT;  report := report || format('cal_chosen=%s ', n);
    -- anchor_sense_id has a foreign key, so anchors must move before the delete.
    UPDATE calibration_responses r SET anchor_sense_id = m.new_id, anchor_vocab_id = 24800
    FROM _map m WHERE r.anchor_sense_id = m.old_id;
    GET DIAGNOSTICS n = ROW_COUNT;  report := report || format('cal_anchors=%s ', n);
    IF EXISTS (SELECT 1 FROM calibration_responses WHERE anchor_vocab_id = 21994) THEN
        RAISE EXCEPTION 'a calibration response still anchors on vocab 21994';
    END IF;
    UPDATE calibration_responses r SET option_sense_ids = ARRAY(
        SELECT coalesce(m.new_id, u.x)
        FROM unnest(r.option_sense_ids) WITH ORDINALITY u(x, ord)
        LEFT JOIN _map m ON m.old_id = u.x ORDER BY u.ord)
    WHERE r.option_sense_ids && (SELECT array_agg(old_id) FROM _map);
    GET DIAGNOSTICS n = ROW_COUNT;  report := report || format('cal_option_arrays=%s ', n);

    -- Tests and questions: [token, sense_id] pairs and sense id arrays.
    UPDATE tests SET vocab_token_map = (
        SELECT jsonb_agg(CASE WHEN jsonb_typeof(e) = 'array' AND (e->>1) ~ '^[0-9]+$'
                                   AND (e->>1)::int IN (SELECT old_id FROM _map)
                              THEN jsonb_build_array(
                                       e->0, (SELECT new_id FROM _map WHERE old_id = (e->>1)::int))
                              ELSE e END)
        FROM jsonb_array_elements(vocab_token_map::jsonb) e)
    WHERE vocab_sense_ids && (SELECT array_agg(old_id) FROM _map);
    GET DIAGNOSTICS n = ROW_COUNT;  report := report || format('token_maps=%s ', n);

    UPDATE tests t SET vocab_sense_ids = ARRAY(
        SELECT y FROM (
            SELECT y, min(ord) AS o FROM (
                SELECT coalesce(m.new_id, u.x) AS y, u.ord
                FROM unnest(t.vocab_sense_ids) WITH ORDINALITY u(x, ord)
                LEFT JOIN _map m ON m.old_id = u.x) z
            GROUP BY y) q ORDER BY o)
    WHERE t.vocab_sense_ids && (SELECT array_agg(old_id) FROM _map);
    GET DIAGNOSTICS n = ROW_COUNT;  report := report || format('tests=%s ', n);

    UPDATE questions q SET sense_ids = ARRAY(
        SELECT y FROM (
            SELECT y, min(ord) AS o FROM (
                SELECT coalesce(m.new_id, u.x) AS y, u.ord
                FROM unnest(q.sense_ids) WITH ORDINALITY u(x, ord)
                LEFT JOIN _map m ON m.old_id = u.x) z
            GROUP BY y) q2 ORDER BY o)
    WHERE q.sense_ids && (SELECT array_agg(old_id) FROM _map);
    GET DIAGNOSTICS n = ROW_COUNT;  report := report || format('questions=%s ', n);

    -- Duplicate content on the old senses (引く keeps its own).
    DELETE FROM exercises WHERE word_sense_id IN (SELECT old_id FROM _map);
    GET DIAGNOSTICS n = ROW_COUNT;  report := report || format('exercises=%s ', n);
    DELETE FROM word_assets WHERE sense_id IN (SELECT old_id FROM _map);
    GET DIAGNOSTICS n = ROW_COUNT;  report := report || format('assets=%s ', n);
    DELETE FROM calibration_anchor_pool
    WHERE sense_id IN (SELECT old_id FROM _map) OR vocab_id = 21994;
    GET DIAGNOSTICS n = ROW_COUNT;  report := report || format('anchor_pool=%s ', n);
    DELETE FROM calibration_distractor_cache
    WHERE anchor_sense_id IN (SELECT old_id FROM _map)
       OR sense_ids && (SELECT array_agg(old_id) FROM _map);
    GET DIAGNOSTICS n = ROW_COUNT;  report := report || format('distractor_cache=%s ', n);

    DELETE FROM dim_vocabulary WHERE id = 21994;   -- cascades to its senses
    GET DIAGNOSTICS n = ROW_COUNT;  report := report || format('vocab_deleted=%s ', n);

    -- Orphaned calibration option rows.
    DELETE FROM calibration_response_options o
    WHERE o.sense_id IS NOT NULL
      AND NOT EXISTS (SELECT 1 FROM dim_word_senses s WHERE s.id = o.sense_id);
    GET DIAGNOSTICS n = ROW_COUNT;  report := report || format('orphan_options_deleted=%s ', n);

    IF dry_run THEN
        RAISE EXCEPTION 'DRY RUN (rolled back): %', report;
    END IF;
    RAISE NOTICE '%', report;
END
$mig$;
