-- junk_lemma_cleanup_numbers_letters_en.sql
--
-- Delete junk vocabulary entries and every row that depends on them:
--   * English: "-" (17912) and "narrative**—remain" (16864), tokenizer debris.
--   * Japanese: 25 bare numbers and single Latin letters (1, 10, 2026, ８, B, T, ...),
--     which are not vocabulary. The pipeline no longer emits them
--     (services/vocabulary/processors/japanese.py::_is_content_lemma).
--
-- Owner-approved, including the learner data on them: the "T" flashcard (never
-- reviewed), its ladder row and 2 knowledge rows, and 9 calibration responses
-- anchored on digits (7 unanswered, 2 answered correctly; their option rows and
-- any paired responses go with them via ON DELETE CASCADE).
--
-- Aborts if any exercise attempt or exercise history points at these senses.

DO $mig$
DECLARE
    dry_run boolean := false;   -- true: roll back at the end and report counts
    n int;
    report text := '';
BEGIN
    CREATE TEMP TABLE _del_vocab ON COMMIT DROP AS
        SELECT id FROM dim_vocabulary
        WHERE id IN (17912, 16864)
           OR (language_id = 3 AND (lemma ~ '^[0-9０-９]+$' OR lemma ~ '^[A-Za-zＡ-Ｚａ-ｚ]$'));
    CREATE TEMP TABLE _del_sense ON COMMIT DROP AS
        SELECT id FROM dim_word_senses WHERE vocab_id IN (SELECT id FROM _del_vocab);
    SELECT count(*) INTO n FROM _del_vocab;  report := report || format('vocab=%s ', n);
    SELECT count(*) INTO n FROM _del_sense;  report := report || format('senses=%s ', n);

    IF EXISTS (SELECT 1 FROM exercise_attempts WHERE sense_id IN (SELECT id FROM _del_sense))
       OR EXISTS (SELECT 1 FROM exercise_attempts a JOIN exercises e ON e.id = a.exercise_id
                  WHERE e.word_sense_id IN (SELECT id FROM _del_sense))
       OR EXISTS (SELECT 1 FROM user_exercise_history WHERE sense_id IN (SELECT id FROM _del_sense))
    THEN
        RAISE EXCEPTION 'exercise attempts or history point at the junk senses; aborting';
    END IF;

    -- Calibration answers anchored on these senses (FK on anchor_sense_id).
    DELETE FROM calibration_responses WHERE anchor_sense_id IN (SELECT id FROM _del_sense);
    GET DIAGNOSTICS n = ROW_COUNT;  report := report || format('cal_responses=%s ', n);
    DELETE FROM calibration_response_options WHERE sense_id IN (SELECT id FROM _del_sense);
    GET DIAGNOSTICS n = ROW_COUNT;  report := report || format('cal_options=%s ', n);
    DELETE FROM calibration_anchor_pool
    WHERE sense_id IN (SELECT id FROM _del_sense) OR vocab_id IN (SELECT id FROM _del_vocab);
    GET DIAGNOSTICS n = ROW_COUNT;  report := report || format('anchor_pool=%s ', n);
    DELETE FROM calibration_distractor_cache
    WHERE anchor_sense_id IN (SELECT id FROM _del_sense)
       OR sense_ids && (SELECT array_agg(id) FROM _del_sense);
    GET DIAGNOSTICS n = ROW_COUNT;  report := report || format('distractor_cache=%s ', n);

    -- Tests and questions keep their other vocabulary.
    UPDATE tests SET vocab_token_map = (
        SELECT jsonb_agg(CASE WHEN jsonb_typeof(e) = 'array' AND (e->>1) ~ '^[0-9]+$'
                                   AND (e->>1)::int IN (SELECT id FROM _del_sense)
                              THEN jsonb_build_array(e->0, 0) ELSE e END)
        FROM jsonb_array_elements(vocab_token_map::jsonb) e)
    WHERE vocab_sense_ids && (SELECT array_agg(id) FROM _del_sense);
    GET DIAGNOSTICS n = ROW_COUNT;  report := report || format('token_maps=%s ', n);
    UPDATE tests SET vocab_sense_ids = ARRAY(
        SELECT x FROM unnest(vocab_sense_ids) x WHERE x NOT IN (SELECT id FROM _del_sense))
    WHERE vocab_sense_ids && (SELECT array_agg(id) FROM _del_sense);
    GET DIAGNOSTICS n = ROW_COUNT;  report := report || format('tests=%s ', n);
    UPDATE questions SET sense_ids = ARRAY(
        SELECT x FROM unnest(sense_ids) x WHERE x NOT IN (SELECT id FROM _del_sense))
    WHERE sense_ids && (SELECT array_agg(id) FROM _del_sense);
    GET DIAGNOSTICS n = ROW_COUNT;  report := report || format('questions=%s ', n);

    -- Learner and queue rows on the senses.
    DELETE FROM user_flashcards WHERE sense_id IN (SELECT id FROM _del_sense);
    GET DIAGNOSTICS n = ROW_COUNT;  report := report || format('flashcards=%s ', n);
    DELETE FROM user_vocabulary_knowledge WHERE sense_id IN (SELECT id FROM _del_sense);
    GET DIAGNOSTICS n = ROW_COUNT;  report := report || format('knowledge=%s ', n);
    DELETE FROM user_word_ladder WHERE sense_id IN (SELECT id FROM _del_sense);
    GET DIAGNOSTICS n = ROW_COUNT;  report := report || format('ladder=%s ', n);
    DELETE FROM word_quiz_results WHERE sense_id IN (SELECT id FROM _del_sense);
    GET DIAGNOSTICS n = ROW_COUNT;  report := report || format('quiz_results=%s ', n);
    DELETE FROM user_word_watchlist WHERE sense_id IN (SELECT id FROM _del_sense);
    GET DIAGNOSTICS n = ROW_COUNT;  report := report || format('watchlist=%s ', n);
    DELETE FROM generation_queue WHERE sense_id IN (SELECT id FROM _del_sense);
    GET DIAGNOSTICS n = ROW_COUNT;  report := report || format('generation_queue=%s ', n);
    DELETE FROM word_upload_queue
    WHERE vocab_id IN (SELECT id FROM _del_vocab) OR sense_id IN (SELECT id FROM _del_sense);
    GET DIAGNOSTICS n = ROW_COUNT;  report := report || format('upload_queue=%s ', n);
    DELETE FROM prestudy_followups WHERE sense_id IN (SELECT id FROM _del_sense);
    GET DIAGNOSTICS n = ROW_COUNT;  report := report || format('prestudy=%s ', n);

    -- Generated content.
    DELETE FROM exercises WHERE word_sense_id IN (SELECT id FROM _del_sense);
    GET DIAGNOSTICS n = ROW_COUNT;  report := report || format('exercises=%s ', n);
    DELETE FROM word_assets WHERE sense_id IN (SELECT id FROM _del_sense);
    GET DIAGNOSTICS n = ROW_COUNT;  report := report || format('assets=%s ', n);

    DELETE FROM dim_vocabulary WHERE id IN (SELECT id FROM _del_vocab);  -- cascades to senses
    GET DIAGNOSTICS n = ROW_COUNT;  report := report || format('vocab_deleted=%s ', n);

    -- Option rows that were distractors in other responses.
    DELETE FROM calibration_response_options o
    WHERE o.sense_id IS NOT NULL
      AND NOT EXISTS (SELECT 1 FROM dim_word_senses s WHERE s.id = o.sense_id);
    GET DIAGNOSTICS n = ROW_COUNT;  report := report || format('orphan_options=%s ', n);

    IF dry_run THEN
        RAISE EXCEPTION 'DRY RUN (rolled back): %', report;
    END IF;
    RAISE NOTICE '%', report;
END
$mig$;
