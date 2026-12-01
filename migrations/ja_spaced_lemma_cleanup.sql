-- ja_spaced_lemma_cleanup.sql
--
-- 1. Delete 89 junk Japanese vocabulary entries and everything that points at them:
--    * 88 space-joined "phrases" (為る ます た, 作る れる ます, ...) created by the
--      2026-06-15/16 phrase-detection run (plus one on 2026-11-27); none has any
--      learner data (attempts, flashcards, ladder, knowledge rows).
--    * そう-様態 (22485): a UniDic homograph annotation that leaked in as a headword.
-- 2. Rename 生物 多様 性 -> 生物多様性 (the one spaced entry that is a real compound).
-- 3. Forbid whitespace in Japanese lemmas from now on.
--
-- The code fixes live in services/vocabulary/{pipeline,word_resolver}.py and
-- processors/japanese.py. Calibration history (calibration_responses and
-- calibration_response_options) is deliberately left untouched.
--
-- Re-runnable: with nothing left to delete it only re-asserts the constraint.

DO $mig$
DECLARE
    dry_run boolean := false;   -- true: roll back at the end and report counts
    n int;
    report text := '';
BEGIN
    CREATE TEMP TABLE _del_vocab ON COMMIT DROP AS
        SELECT id FROM dim_vocabulary
        WHERE (id = 22485 AND lemma = 'そう-様態')
           OR (language_id = 3 AND lemma ~ '[ 　]' AND lemma <> '生物 多様 性');
    CREATE TEMP TABLE _del_sense ON COMMIT DROP AS
        SELECT id FROM dim_word_senses WHERE vocab_id IN (SELECT id FROM _del_vocab);
    SELECT count(*) INTO n FROM _del_vocab;  report := report || format('vocab=%s ', n);
    SELECT count(*) INTO n FROM _del_sense;  report := report || format('senses=%s ', n);

    -- Test token maps are [token, sense_id] pairs; 0 is the "no vocab" marker.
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

    DELETE FROM exercises WHERE word_sense_id IN (SELECT id FROM _del_sense);
    GET DIAGNOSTICS n = ROW_COUNT;  report := report || format('exercises=%s ', n);
    DELETE FROM word_assets WHERE sense_id IN (SELECT id FROM _del_sense);
    GET DIAGNOSTICS n = ROW_COUNT;  report := report || format('assets=%s ', n);

    DELETE FROM calibration_anchor_pool
    WHERE sense_id IN (SELECT id FROM _del_sense) OR vocab_id IN (SELECT id FROM _del_vocab);
    GET DIAGNOSTICS n = ROW_COUNT;  report := report || format('anchor_pool=%s ', n);
    DELETE FROM calibration_distractor_cache
    WHERE anchor_sense_id IN (SELECT id FROM _del_sense)
       OR sense_ids && (SELECT array_agg(id) FROM _del_sense);
    GET DIAGNOSTICS n = ROW_COUNT;  report := report || format('distractor_cache=%s ', n);

    DELETE FROM dim_vocabulary WHERE id IN (SELECT id FROM _del_vocab);  -- cascades to senses
    GET DIAGNOSTICS n = ROW_COUNT;  report := report || format('vocab_deleted=%s ', n);

    -- The one real compound.
    UPDATE dim_word_senses SET pronunciation = regexp_replace(pronunciation, '[ 　]', '', 'g')
    WHERE vocab_id = 22825 AND pronunciation ~ '[ 　]';
    UPDATE calibration_anchor_pool SET lemma = '生物多様性' WHERE vocab_id = 22825;
    UPDATE dim_vocabulary
    SET lemma = '生物多様性', reading = regexp_replace(reading, '[ 　]', '', 'g')
    WHERE id = 22825 AND lemma = '生物 多様 性'
      AND NOT EXISTS (SELECT 1 FROM dim_vocabulary
                      WHERE language_id = 3 AND lemma = '生物多様性');
    GET DIAGNOSTICS n = ROW_COUNT;  report := report || format('renamed=%s ', n);

    IF NOT EXISTS (SELECT 1 FROM pg_constraint
                   WHERE conrelid = 'dim_vocabulary'::regclass
                     AND conname = 'chk_ja_lemma_no_spaces') THEN
        -- NOT VALID: brief lock now, existing rows validated below (migrations/CLAUDE.md).
        ALTER TABLE dim_vocabulary ADD CONSTRAINT chk_ja_lemma_no_spaces
            CHECK (language_id <> 3 OR lemma !~ '[ 　]') NOT VALID;
    END IF;

    IF dry_run THEN
        RAISE EXCEPTION 'DRY RUN (rolled back): %', report;
    END IF;
    RAISE NOTICE '%', report;
END
$mig$;

ALTER TABLE dim_vocabulary VALIDATE CONSTRAINT chk_ja_lemma_no_spaces;
