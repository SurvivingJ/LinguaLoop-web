-- =============================================================================
-- calibration_level_evidence.sql  (level test evidence; ADR-095, revised 2026-12-30)
-- =============================================================================
-- Purpose: a level test asks the word itself, so its answer decides how the word is
-- rated. Until now a finished word went through update_vocabulary_from_word_tests_batch,
-- whose frequency prior and one right answer reach at most p 0.69 for a word under
-- Zipf 5, below the 0.75 every "rated known" rule asks for; and a word with only one of
-- its two questions right wrote nothing, so it showed as "not yet seen".
--
--   calibration_level_write_evidence(root response) writes what one finished word showed:
--     right    meaning right, and reading right or not asked
--              -> direct check, right; p at least 0.75; the misses this level test had
--                 written for the word since it was last right are taken back (the latest
--                 answer is the one counted, as on the level page). Misses from
--                 exercises and quizzes stay.
--     wrong    meaning wrong or "I don't know"
--              -> direct check, wrong; p never goes up
--     partial  meaning right and reading wrong, or only a reading was asked and it was right
--              -> a row that says "seen" (status 'encountered', p 0.20-0.45, no evidence
--                 counted) if the word has none; a word with a row is left alone
--     A word asked only for its reading, answered wrong, writes nothing.
--     'user_marked_unknown' is kept, as everywhere.
--   calibration_level_answer: calls it when a word is complete. Nothing else in it changes.
--
-- A later wrong answer takes a word at 0.75 down to about 0.21, and "rated known" also
-- needs more right than wrong direct checks, so a word can still lose the rating.
--
-- REQUIRES: calibration_level_test.sql applied. Idempotent. No row is touched; the words
-- already tested are calibration_level_evidence_backfill.sql.
-- App code does not depend on it: apply before or after the deploy.
-- REQUIRES USER APPROVAL TO APPLY LIVE.
-- Rollback: migrations/calibration_level_evidence_rollback.sql.
-- =============================================================================

BEGIN;

DO $$
BEGIN
  IF to_regprocedure('public.calibration_level_answer(uuid,uuid,bigint,smallint,integer)') IS NULL THEN
    RAISE EXCEPTION 'apply migrations/calibration_level_test.sql first';
  END IF;
END $$;

CREATE OR REPLACE FUNCTION public.calibration_level_write_evidence(p_root_id bigint)
RETURNS text
LANGUAGE plpgsql VOLATILE SECURITY DEFINER
SET search_path = public, pg_temp
AS $$
DECLARE
    c_known  constant numeric := 0.75;      -- the "rated known" line
    v_root   calibration_responses%ROWTYPE;
    v_lang   smallint;
    v_lemma  text;
    v_prior  numeric;
    v_read   boolean;
    v_kind   text;
    v_p      numeric;
    v_undo   integer := 0;
BEGIN
    SELECT * INTO v_root FROM calibration_responses WHERE id = p_root_id AND answered_at IS NOT NULL;
    IF NOT FOUND THEN
        RETURN 'none';
    END IF;
    SELECT word_language_id INTO v_lang FROM calibration_sessions
     WHERE id = v_root.session_id AND mode = 'level';
    IF NOT FOUND THEN
        RAISE EXCEPTION 'response % is not a level-test answer', p_root_id USING ERRCODE = '22023';
    END IF;

    SELECT q.is_correct INTO v_read FROM calibration_responses q
     WHERE q.pair_response_id = v_root.id AND q.item_kind = 'reading' AND q.answered_at IS NOT NULL
     ORDER BY q.id DESC LIMIT 1;
    v_kind := CASE WHEN v_root.item_kind = 'reading'
                   THEN CASE WHEN v_root.is_correct THEN 'partial' ELSE 'none' END
                   WHEN NOT v_root.is_correct THEN 'wrong'
                   WHEN v_read IS FALSE THEN 'partial'
                   ELSE 'right' END;
    IF v_kind = 'none' THEN
        RETURN v_kind;
    END IF;

    -- The same frequency prior as update_vocabulary_from_word_tests_batch.
    SELECT v.lemma,
           CASE WHEN v.frequency_rank IS NULL THEN 0.10
                WHEN v.frequency_rank >= 6.0 THEN 0.85
                WHEN v.frequency_rank >= 5.0 THEN 0.65
                WHEN v.frequency_rank >= 4.0 THEN 0.35
                WHEN v.frequency_rank >= 3.0 THEN 0.15
                ELSE 0.05 END
      INTO v_lemma, v_prior
      FROM dim_vocabulary v WHERE v.id = v_root.anchor_vocab_id;

    IF v_kind = 'partial' THEN
        v_p := least(greatest(v_prior, 0.20), 0.45);
        -- A row on any definition of the word's first meaning counts: the report rates a word
        -- by its newest row, so a second one here could take a rating away.
        INSERT INTO user_vocabulary_knowledge
            (user_id, sense_id, language_id, p_known, status, evidence_count, last_evidence_at, updated_at)
        SELECT v_root.user_id, v_root.anchor_sense_id, v_lang, v_p, bkt_status(v_p), 0, now(), now()
         WHERE NOT EXISTS (SELECT 1 FROM user_vocabulary_knowledge k
                             JOIN dim_word_senses d ON d.id = k.sense_id AND d.sense_rank = 1
                            WHERE k.user_id = v_root.user_id AND d.vocab_id = v_root.anchor_vocab_id)
        ON CONFLICT (user_id, sense_id) DO NOTHING;
        RETURN v_kind;
    END IF;

    SELECT k.p_known INTO v_p FROM user_vocabulary_knowledge k
     WHERE k.user_id = v_root.user_id AND k.sense_id = v_root.anchor_sense_id
       FOR UPDATE;
    v_p := coalesce(v_p, v_prior);

    IF v_kind = 'wrong' THEN
        v_p := least(v_p, bkt_update_word_test(v_p, false));
    ELSE
        v_p := greatest(bkt_update_word_test(v_p, true), c_known);
        -- Earlier level misses of this word that wrote a wrong check: its meaning was
        -- wrong and the word was finished (reading answered, or none to ask), after the
        -- last time it was right.
        WITH h AS (
            SELECT m.id, m.is_correct AS ok, q.is_correct AS read_ok
              FROM calibration_responses m
              JOIN calibration_sessions s ON s.id = m.session_id
              LEFT JOIN LATERAL (
                   SELECT r.is_correct FROM calibration_responses r
                    WHERE r.pair_response_id = m.id AND r.item_kind = 'reading' AND r.answered_at IS NOT NULL
                    ORDER BY r.id DESC LIMIT 1) q ON true
             WHERE m.user_id = v_root.user_id AND m.anchor_vocab_id = v_root.anchor_vocab_id
               AND m.anchor_sense_id = v_root.anchor_sense_id
               AND m.item_kind = 'meaning' AND m.answered_at IS NOT NULL AND m.id < v_root.id
               AND s.mode = 'level' AND s.word_language_id = v_lang
               AND (q.is_correct IS NOT NULL
                    OR calibration_placement_reading_exempt(v_lemma, v_lang)
                    OR s.result -> 'r' @> to_jsonb(m.anchor_vocab_id))
        )
        SELECT count(*) INTO v_undo FROM h
         WHERE NOT h.ok
           AND h.id > coalesce((SELECT max(h2.id) FROM h h2 WHERE h2.ok AND h2.read_ok IS NOT FALSE), 0);
    END IF;

    INSERT INTO user_vocabulary_knowledge AS k
        (user_id, sense_id, language_id, p_known, status, evidence_count,
         word_test_correct, word_test_wrong, last_evidence_at, updated_at)
    VALUES (v_root.user_id, v_root.anchor_sense_id, v_lang, v_p, bkt_status(v_p), 1,
            CASE WHEN v_kind = 'right' THEN 1 ELSE 0 END,
            CASE WHEN v_kind = 'right' THEN 0 ELSE 1 END, now(), now())
    ON CONFLICT (user_id, sense_id) DO UPDATE SET
        p_known           = EXCLUDED.p_known,
        status            = CASE WHEN k.status = 'user_marked_unknown' THEN k.status ELSE EXCLUDED.status END,
        evidence_count    = coalesce(k.evidence_count, 0) + 1,
        word_test_correct = coalesce(k.word_test_correct, 0) + EXCLUDED.word_test_correct,
        word_test_wrong   = greatest(coalesce(k.word_test_wrong, 0) - v_undo, 0) + EXCLUDED.word_test_wrong,
        last_evidence_at  = now(),
        updated_at        = now();
    RETURN v_kind;
END;
$$;

-- -----------------------------------------------------------------------------
-- Grade one answer: as calibration_level_test.sql defines it, except that the evidence
-- of a finished word is written by the function above.
-- -----------------------------------------------------------------------------
CREATE OR REPLACE FUNCTION public.calibration_level_answer(
    p_user_id uuid, p_session_id uuid, p_response_id bigint, p_position smallint,
    p_latency_ms integer)
RETURNS jsonb
LANGUAGE plpgsql VOLATILE SECURITY DEFINER
SET search_path = public, pg_temp
AS $$
DECLARE
    v_s       calibration_sessions%ROWTYPE;
    v_r       calibration_responses%ROWTYPE;
    v_root_id bigint;
    v_correct boolean;
    v_lemma   text;
    v_next    jsonb;
BEGIN
    SELECT * INTO v_s FROM calibration_sessions
     WHERE id = p_session_id AND user_id = p_user_id AND mode = 'level'
       FOR UPDATE;
    IF NOT FOUND THEN
        RAISE EXCEPTION 'level session not found' USING ERRCODE = 'P0002';
    END IF;
    SELECT * INTO v_r FROM calibration_responses
     WHERE id = p_response_id AND session_id = p_session_id AND user_id = p_user_id
       FOR UPDATE;
    IF NOT FOUND THEN
        RAISE EXCEPTION 'response % is not in this session', p_response_id USING ERRCODE = '22023';
    END IF;
    IF v_r.answered_at IS NOT NULL THEN
        RAISE EXCEPTION 'response % already answered', p_response_id USING ERRCODE = '22023';
    END IF;
    IF p_position IS NOT NULL
       AND (p_position < 0 OR p_position >= coalesce(cardinality(v_r.option_sense_ids), 0)) THEN
        RAISE EXCEPTION 'invalid position %', p_position USING ERRCODE = '22023';
    END IF;

    v_correct := (p_position IS NOT NULL AND p_position = v_r.key_position);

    UPDATE calibration_responses
       SET chosen_position = p_position,
           chosen_sense_id = CASE WHEN p_position IS NOT NULL THEN v_r.option_sense_ids[p_position + 1] END,
           is_correct      = v_correct,
           latency_ms      = CASE WHEN p_latency_ms IS NOT NULL
                                  THEN least(greatest(p_latency_ms, 0), 600000) END,
           answered_at     = clock_timestamp()
     WHERE id = p_response_id;

    UPDATE calibration_sessions
       SET items_answered = items_answered + 1,
           items_correct  = items_correct + CASE WHEN v_correct THEN 1 ELSE 0 END
     WHERE id = p_session_id;

    IF v_r.item_kind = 'meaning' THEN
        SELECT lemma INTO v_lemma FROM dim_vocabulary WHERE id = v_r.anchor_vocab_id;
        IF NOT calibration_placement_reading_exempt(v_lemma, v_s.word_language_id) THEN
            v_next := calibration_placement_build_reading(
                p_session_id, p_user_id, v_s.word_language_id, v_r.anchor_vocab_id, v_lemma,
                v_r.anchor_zipf, v_r.zipf_band, v_r.id, NULL, random());
            IF v_next IS NULL THEN
                PERFORM calibration_level_skip(p_session_id, 'r', v_r.anchor_vocab_id);
            END IF;
        END IF;
    END IF;

    IF v_next IS NOT NULL THEN
        RETURN jsonb_build_object('is_correct', v_correct, 'kind', v_r.item_kind,
                                  'next_item', v_next, 'reveal', NULL);
    END IF;

    -- The word is complete.
    v_root_id := coalesce(v_r.pair_response_id, v_r.id);
    PERFORM calibration_level_write_evidence(v_root_id);

    RETURN jsonb_build_object('is_correct', v_correct, 'kind', v_r.item_kind, 'next_item', NULL,
                              'reveal', calibration_placement_reveal(v_root_id));
END;
$$;

REVOKE ALL ON FUNCTION public.calibration_level_write_evidence(bigint) FROM PUBLIC, anon, authenticated;
GRANT EXECUTE ON FUNCTION public.calibration_level_write_evidence(bigint) TO service_role;
REVOKE ALL ON FUNCTION public.calibration_level_answer(uuid, uuid, bigint, smallint, integer) FROM PUBLIC, anon, authenticated;
GRANT EXECUTE ON FUNCTION public.calibration_level_answer(uuid, uuid, bigint, smallint, integer) TO service_role;

COMMIT;
