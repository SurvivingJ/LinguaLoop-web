-- sense_fixes_task_1374.sql - four ladder words with a wrong dictionary entry
-- Date: 2026-12-22. Data only. Approved by the owner (TASK-1374).
--
-- 1. 干: the only entry was gan4 "to do", but 12 of the 14 tests linked to it
--    use gan1 "dry". Adds "dry" (rank 2) and links those tests, their questions
--    and the learner rows to it. The learner met the word only in a "dry" test.
--    The two "to do" tests keep the old entry.
-- 2. ソフト: one entry held "soft" and "software". All 4 tests mean software,
--    so the entry in use becomes "software" and "soft" is added as rank 2.
-- 3. 坐在 is 坐 + 在: learner rows and questions move to 坐 (11626). The tests
--    are re-split by scripts/retire_zh_fake_words.py --words 坐在, run after this.
-- 4. 中国 (ja): a country name. Marked 'proper', as 日本 is, which keeps it off
--    the ladder; its ladder row (introduction only, no ladder exercises answered) is removed.
--    The learner's drill answers stay in exercise_attempts.
--
-- The vector of 105526 is cleared because its meaning changed. It and the two
-- new entries need scripts/backfill_sense_embeddings.py.

DO $mig$
DECLARE
    dry_run boolean := false;   -- true: roll back at the end and report counts
    dry_tests uuid[] := ARRAY[
        'ade8e587-ce13-4e56-9858-dec0a710d424','4030db89-78f9-476f-8e86-bb387bdfa66f',
        '7da89ace-8e8e-48d6-9f7b-05a137416128','448826e8-627a-4ff9-92ca-85c9e6628e01',
        '7492828e-253c-4c4a-952d-fbfc12a84693','c046897b-96d7-480a-87e7-720e95f2dd5d',
        '0ae2e962-1693-4acf-8ae4-981a552d8be2','6ff700da-b34a-404e-a4f3-e0705401f821',
        'b11d21c1-ac8c-47a2-b0c2-22713f3d8161','b47c6a21-cb15-4bda-8568-a26f81a0a3cb',
        'acfa41b2-0cee-47d5-8cf3-b4e73d2df314','d1940c54-63d1-447d-b92f-dc47e7326760']::uuid[];
    dry_id int;
    n int;
    report text := '';
BEGIN
    IF EXISTS (SELECT 1 FROM dim_word_senses WHERE vocab_id IN (12296, 34859) AND sense_rank > 1) THEN
        RAISE EXCEPTION 'a second sense of 干 or ソフト already exists';
    END IF;
    IF EXISTS (SELECT 1 FROM exercise_attempts WHERE sense_id IN (11413, 12288, 24378))
       OR EXISTS (SELECT 1 FROM user_exercise_history WHERE sense_id IN (11413, 12288, 24378)) THEN
        RAISE EXCEPTION 'practice history points at an old sense';
    END IF;

    -- New entries: 干 "dry", ソフト "soft"
    INSERT INTO dim_word_senses (vocab_id, definition_language_id, definition_level, sense_rank,
                                 definition, example_sentence, pronunciation, source, source_ref,
                                 is_validated, gen_confidence)
    SELECT v.vocab_id, v.lang, v.level, 2, v.def,
           CASE WHEN v.native THEN v.example END, v.pron,
           CASE WHEN v.native THEN 'llm' ELSE 'llm_gloss' END,
           CASE WHEN v.native THEN 'claude-code:batch-sense-generation v2'
                ELSE 'claude-code:cross-language-glosses v1' END,
           v.native, CASE WHEN v.native THEN 0.95 END
    FROM (VALUES
        (12296, 1, 'simple',   '没有水，不湿。', true,  '衣服已经干了。', 'gān (gan1)'),
        (12296, 1, 'standard', '没有水分或水分很少，不湿。', true,  '衣服已经干了。', 'gān (gan1)'),
        (12296, 2, 'simple',   'dry', false, NULL, 'gān (gan1)'),
        (12296, 2, 'standard', 'dry; having little or no water or moisture', false, NULL, 'gān (gan1)'),
        (12296, 3, 'simple',   '乾いている', false, NULL, 'gān (gan1)'),
        (12296, 3, 'standard', '乾いている；水分がない、またはとても少ないこと', false, NULL, 'gān (gan1)'),
        (34859, 3, 'simple',   'やわらかくて、やさしいかんじがするようす。', true, 'このタオルはとてもソフトです。', 'そふと'),
        (34859, 3, 'standard', '手ざわりや話し方などが、柔らかく穏やかなさま。', true, 'このタオルはとてもソフトです。', 'そふと'),
        (34859, 2, 'simple',   'soft', false, NULL, 'そふと'),
        (34859, 2, 'standard', 'soft; gentle in touch, sound or manner', false, NULL, 'そふと'),
        (34859, 1, 'simple',   '柔软', false, NULL, 'そふと'),
        (34859, 1, 'standard', '柔软；柔和 —— 指手感、声音或态度', false, NULL, 'そふと')
    ) v(vocab_id, lang, level, def, native, example, pron);
    GET DIAGNOSTICS n = ROW_COUNT;
    report := report || format('new_rows=%s ', n);
    SELECT id INTO STRICT dry_id FROM dim_word_senses
     WHERE vocab_id = 12296 AND sense_rank = 2 AND definition_language_id = 1 AND definition_level = 'standard';

    -- 干: tests, questions, learner rows
    UPDATE tests t SET
        vocab_sense_ids = array_replace(t.vocab_sense_ids, 11413, dry_id),
        vocab_token_map = (SELECT jsonb_agg(CASE WHEN x->>1 = '11413' THEN jsonb_build_array(x->0, dry_id) ELSE x END ORDER BY o)
                           FROM jsonb_array_elements(t.vocab_token_map) WITH ORDINALITY AS e(x, o))
     WHERE t.id = ANY(dry_tests) AND 11413 = ANY(t.vocab_sense_ids);
    GET DIAGNOSTICS n = ROW_COUNT;
    report := report || format('dry_tests=%s ', n);
    IF n <> 12 THEN RAISE EXCEPTION 'expected 12 tests, got %', n; END IF;
    UPDATE questions SET sense_ids = array_replace(sense_ids, 11413, dry_id)
     WHERE test_id = ANY(dry_tests) AND 11413 = ANY(sense_ids);
    GET DIAGNOSTICS n = ROW_COUNT; report := report || format('dry_questions=%s ', n);
    UPDATE user_vocabulary_knowledge SET sense_id = dry_id WHERE sense_id = 11413;
    GET DIAGNOSTICS n = ROW_COUNT; report := report || format('dry_knowledge=%s ', n);
    UPDATE user_word_ladder SET sense_id = dry_id WHERE sense_id = 11413;
    GET DIAGNOSTICS n = ROW_COUNT; report := report || format('dry_ladder=%s ', n);
    UPDATE user_flashcards SET sense_id = dry_id, example_sentence = '衣服已经干了。' WHERE sense_id = 11413;
    GET DIAGNOSTICS n = ROW_COUNT; report := report || format('dry_cards=%s ', n);

    -- ソフト: the entry in use now means software only
    UPDATE dim_word_senses d SET definition = v.def,
           embedding = CASE WHEN d.id = 105526 THEN NULL ELSE d.embedding END
      FROM (VALUES
        (105525, 'コンピューターやスマホを、いろいろなことにつかうためのプログラム。'),
        (105526, 'コンピューターなどに、決まった仕事をさせるためのプログラム。'),
        (107615, 'software'),
        (107616, 'software — a program that runs on a computer or phone'),
        (107617, '软件'),
        (107618, '软件 —— 在电脑或手机上运行的程序')
      ) v(id, def) WHERE d.id = v.id;
    GET DIAGNOSTICS n = ROW_COUNT; report := report || format('software_rows=%s ', n);
    UPDATE calibration_anchor_pool p SET definition = d.definition, has_embedding = false
      FROM dim_word_senses d WHERE d.id = p.sense_id AND p.sense_id IN (105526, 107616, 107618);
    GET DIAGNOSTICS n = ROW_COUNT; report := report || format('pool=%s ', n);

    -- 坐在 -> 坐
    UPDATE questions SET sense_ids = CASE WHEN 11626 = ANY(sense_ids)
            THEN array_remove(array_remove(sense_ids, 12288), 24378)
            ELSE array_replace(array_replace(sense_ids, 24378, 12288), 12288, 11626) END
     WHERE sense_ids && ARRAY[12288, 24378];
    GET DIAGNOSTICS n = ROW_COUNT; report := report || format('sit_questions=%s ', n);
    UPDATE user_vocabulary_knowledge SET sense_id = 11626 WHERE sense_id = 12288;
    GET DIAGNOSTICS n = ROW_COUNT; report := report || format('sit_knowledge=%s ', n);
    UPDATE user_word_ladder SET sense_id = 11626 WHERE sense_id = 12288;
    GET DIAGNOSTICS n = ROW_COUNT; report := report || format('sit_ladder=%s ', n);

    -- 中国 is a name
    UPDATE dim_vocabulary SET semantic_class = 'proper' WHERE id = 23856 AND lemma = '中国' AND language_id = 3;
    DELETE FROM user_word_ladder WHERE sense_id = 41267 AND word_state = 'intro' AND total_attempts = 0;
    GET DIAGNOSTICS n = ROW_COUNT; report := report || format('china_ladder=%s', n);

    IF dry_run THEN RAISE EXCEPTION 'DRY RUN, rolled back: %', report; END IF;
    RAISE NOTICE '%', report;
END
$mig$;
