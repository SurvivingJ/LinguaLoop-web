-- =============================================================================
-- calibration_level_evidence_rollback.sql — reverses calibration_level_evidence.sql
-- =============================================================================
-- Restores calibration_level_answer exactly as calibration_level_test.sql defines it and
-- drops the evidence function. Knowledge rows already written stay; to take back the
-- words updated by the backfill, run calibration_level_evidence_backfill_rollback.sql.
-- REQUIRES USER APPROVAL TO APPLY LIVE.
-- =============================================================================

BEGIN;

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
    v_root    calibration_responses%ROWTYPE;
    v_correct boolean;
    v_read_ok boolean;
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
    SELECT * INTO v_root FROM calibration_responses WHERE id = coalesce(v_r.pair_response_id, v_r.id);
    IF v_root.item_kind = 'meaning' THEN
        SELECT q.is_correct INTO v_read_ok FROM calibration_responses q
         WHERE q.pair_response_id = v_root.id AND q.item_kind = 'reading' AND q.answered_at IS NOT NULL
         ORDER BY q.id DESC LIMIT 1;
        IF NOT v_root.is_correct OR coalesce(v_read_ok, true) THEN
            PERFORM * FROM update_vocabulary_from_word_tests_batch(
                p_user_id, v_s.word_language_id,
                jsonb_build_array(jsonb_build_object('sense_id', v_root.anchor_sense_id,
                                                     'is_correct', v_root.is_correct)));
        END IF;
    END IF;

    RETURN jsonb_build_object('is_correct', v_correct, 'kind', v_r.item_kind, 'next_item', NULL,
                              'reveal', calibration_placement_reveal(v_root.id));
END;
$$;

REVOKE ALL ON FUNCTION public.calibration_level_answer(uuid, uuid, bigint, smallint, integer) FROM PUBLIC, anon, authenticated;
GRANT EXECUTE ON FUNCTION public.calibration_level_answer(uuid, uuid, bigint, smallint, integer) TO service_role;

DROP FUNCTION IF EXISTS public.calibration_level_write_evidence(bigint);

COMMIT;
