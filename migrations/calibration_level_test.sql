-- =============================================================================
-- calibration_level_test.sql  (TASK-1399, level test; ADR-095)
-- =============================================================================
-- Purpose: a level test asks a learner EVERY word of one exam level (HSK, JLPT):
-- its meaning, then (zh, ja) its reading. It is a session mode of the vocabulary
-- check, and it reuses the placement's item builders, so a question looks and is
-- graded exactly like a placement question (ADR-057, ADR-060).
--
--   calibration_sessions.mode = 'level': one row per (user, word language,
--   definition language), never ended. result holds {"since", "m": [vocab_id],
--   "r": [vocab_id]}: words whose meaning / reading question could not be built
--   (dropped after 30 days, so a rebuilt pool is tried again).
--   calibration_responses rows: item_kind meaning | reading, instrument NULL on
--   meaning rows, so knowledge_calibration_inputs (the vocabulary estimate) never
--   reads them: a level is not a random sample.
--
--   calibration_level_words(user, L, D, vocab_ids)      per word: askable + latest answers
--   calibration_level_next(user, session, vocab_ids, since)
--   calibration_level_answer(user, session, response, position, latency)
--   calibration_level_summary(user, L, D, vocab_ids, level_idx)
--   calibration_level_missed(user, L, D, vocab_ids, limit, offset)
--   calibration_level_ledger(user, L, since)           misses for the practice queue
--
-- Also redefines calibration_placement_candidates: level answers no longer count
-- toward the placement's 180-day "do not ask again". A tested level would
-- otherwise leave the placement only the words outside it, and bias its estimate.
--
-- Evidence (written when a word is complete, through the check's batch function):
--   meaning wrong or "I don't know"                -> direct check, wrong
--   meaning right and reading right (or exempt, or
--   no reading question can be built)              -> direct check, right
--   meaning right, reading wrong                   -> nothing (reading practice)
--   reading only (no definition in D)              -> nothing
--
-- REQUIRES: calibration_placement.sql, calibration_placement_rpcs.sql applied.
-- Idempotent and re-runnable. No row is touched.
-- REQUIRES USER APPROVAL TO APPLY LIVE. Apply BEFORE deploying the app code.
-- Rollback: migrations/calibration_level_test_rollback.sql.
-- =============================================================================

BEGIN;

DO $$
BEGIN
  IF to_regprocedure('public.calibration_placement_meaning_parts(integer,smallint,smallint,text,text)') IS NULL THEN
    RAISE EXCEPTION 'apply migrations/calibration_placement_rpcs.sql first';
  END IF;
END $$;

ALTER TABLE public.calibration_sessions DROP CONSTRAINT IF EXISTS calibration_sessions_mode_chk;
ALTER TABLE public.calibration_sessions ADD CONSTRAINT calibration_sessions_mode_chk
  CHECK (mode IN ('definition', 'pronunciation', 'placement', 'level')) NOT VALID;

CREATE UNIQUE INDEX IF NOT EXISTS uq_calibration_sessions_level
  ON public.calibration_sessions (user_id, word_language_id, definition_language_id)
  WHERE mode = 'level';

-- -----------------------------------------------------------------------------
-- The placement's candidates, now blind to level-test answers (see header).
-- -----------------------------------------------------------------------------
CREATE OR REPLACE FUNCTION public.calibration_placement_candidates(
    p_user_id uuid, p_session_id uuid, p_word_language_id smallint,
    p_definition_language_id smallint, p_band smallint, p_exclude_days integer)
RETURNS TABLE (sense_id integer, vocab_id integer, lemma text, definition text,
               zipf real, zipf_band smallint)
LANGUAGE sql STABLE
SET search_path = public, pg_temp
AS $$
    SELECT p.sense_id, p.vocab_id, p.lemma, s.definition, p.zipf, p.zipf_band
      FROM calibration_anchor_pool p
      JOIN dim_word_senses s ON s.id = p.sense_id AND s.sense_rank = 1
     WHERE p.word_language_id = p_word_language_id
       AND p.definition_language_id = p_definition_language_id
       AND p.has_embedding
       AND (p_band IS NULL OR p.zipf_band = p_band)
       AND NOT EXISTS (SELECT 1 FROM calibration_anchor_blocklist b WHERE b.sense_id = p.sense_id)
       AND NOT EXISTS (SELECT 1 FROM calibration_responses r
                        WHERE r.session_id = p_session_id AND r.anchor_vocab_id = p.vocab_id)
       AND NOT EXISTS (SELECT 1 FROM calibration_responses r
                         JOIN calibration_sessions cs ON cs.id = r.session_id
                        WHERE r.user_id = p_user_id
                          AND r.anchor_vocab_id = p.vocab_id
                          AND cs.mode <> 'level'
                          AND r.answered_at IS NOT NULL
                          AND r.answered_at > now() - make_interval(days => greatest(coalesce(p_exclude_days, 180), 0)));
$$;

-- -----------------------------------------------------------------------------
-- Per word of a list: can each question be asked, and the latest answer to it
-- (over every level-test session of the word language). askable is the cheap
-- test (a pool row); a word that still cannot be built is remembered on the
-- session by calibration_level_next.
--   p_before  only answers before this instant (NULL = all).
-- -----------------------------------------------------------------------------
CREATE OR REPLACE FUNCTION public.calibration_level_words(
    p_user_id uuid, p_word_language_id smallint, p_definition_language_id smallint,
    p_vocab_ids integer[], p_before timestamptz DEFAULT NULL)
RETURNS TABLE (vocab_id integer, lemma text, exempt boolean, can_m boolean, can_r boolean,
               m_ok boolean, m_idk boolean, m_at timestamptz,
               r_ok boolean, r_idk boolean, r_tone boolean, r_at timestamptz)
LANGUAGE sql STABLE
SET search_path = public, pg_temp
AS $$
    -- One UNION ALL and one GROUP BY instead of joins: the planner estimates these
    -- parts at a few rows, and nested loops over a whole level took seconds.
    WITH sess AS (
        SELECT cs.definition_language_id AS d,
               CASE WHEN (cs.result ->> 'since')::timestamptz > now() - interval '30 days'
                    THEN cs.result END AS skip
          FROM calibration_sessions cs
         WHERE cs.user_id = p_user_id AND cs.word_language_id = p_word_language_id AND cs.mode = 'level'
    ),
    ans AS (
        SELECT DISTINCT ON (r.anchor_vocab_id, r.item_kind)
               r.anchor_vocab_id AS v, r.item_kind AS k, r.is_correct AS ok,
               r.chosen_position IS NULL AS idk,
               coalesce(r.option_roles[r.chosen_position + 1] = 'KT', false) AS tone,
               r.answered_at AS at
          FROM calibration_responses r
          JOIN calibration_sessions cs ON cs.id = r.session_id
         WHERE r.user_id = p_user_id AND r.answered_at IS NOT NULL
           AND r.anchor_vocab_id = ANY (p_vocab_ids)
           AND cs.mode = 'level' AND cs.word_language_id = p_word_language_id
           AND (p_before IS NULL OR r.answered_at < p_before)
         ORDER BY r.anchor_vocab_id, r.item_kind, r.answered_at DESC, r.id DESC
    ),
    f (v, tag, ok, idk, tone, at) AS (
        SELECT u.v, 'id', NULL::boolean, NULL::boolean, NULL::boolean, NULL::timestamptz
          FROM unnest(p_vocab_ids) AS u(v)
        UNION ALL
        SELECT a.v, a.k, a.ok, a.idk, a.tone, a.at FROM ans a
        UNION ALL
        SELECT p.vocab_id, 'can_m', NULL, NULL, NULL, NULL
          FROM calibration_anchor_pool p
          JOIN dim_word_senses s ON s.id = p.sense_id AND s.sense_rank = 1
         WHERE p.word_language_id = p_word_language_id
           AND p.definition_language_id = p_definition_language_id
           AND p.vocab_id = ANY (p_vocab_ids) AND p.has_embedding
           AND NOT EXISTS (SELECT 1 FROM calibration_anchor_blocklist b WHERE b.sense_id = p.sense_id)
        UNION ALL
        SELECT p.vocab_id, 'can_r', NULL, NULL, NULL, NULL
          FROM calibration_anchor_pool p
          JOIN dim_word_senses s ON s.id = p.sense_id AND s.sense_rank = 1
           AND s.definition_level = 'standard'
         WHERE p_word_language_id IN (1, 3)
           AND p.word_language_id = p_word_language_id
           AND p.definition_language_id = p_word_language_id
           AND p.vocab_id = ANY (p_vocab_ids) AND p.has_pronunciation
           AND NOT EXISTS (SELECT 1 FROM calibration_anchor_blocklist b WHERE b.sense_id = p.sense_id)
           AND calibration_placement_well_formed_reading(
                   calibration_display_pronunciation(s.pronunciation, p_word_language_id), p_word_language_id)
        UNION ALL
        SELECT x::integer, 'no_m', NULL, NULL, NULL, NULL
          FROM sess, jsonb_array_elements_text(coalesce(sess.skip -> 'm', '[]')) AS x
         WHERE sess.d = p_definition_language_id
        UNION ALL
        SELECT x::integer, 'no_r', NULL, NULL, NULL, NULL
          FROM sess, jsonb_array_elements_text(coalesce(sess.skip -> 'r', '[]')) AS x
    ),
    g AS (
        SELECT f.v,
               bool_or(f.tag = 'can_m') AND NOT bool_or(f.tag = 'no_m') AS can_m,
               bool_or(f.tag = 'can_r') AND NOT bool_or(f.tag = 'no_r') AS can_r,
               bool_or(f.ok)   FILTER (WHERE f.tag = 'meaning') AS m_ok,
               bool_or(f.idk)  FILTER (WHERE f.tag = 'meaning') AS m_idk,
               max(f.at)       FILTER (WHERE f.tag = 'meaning') AS m_at,
               bool_or(f.ok)   FILTER (WHERE f.tag = 'reading') AS r_ok,
               bool_or(f.idk)  FILTER (WHERE f.tag = 'reading') AS r_idk,
               bool_or(f.tone) FILTER (WHERE f.tag = 'reading') AS r_tone,
               max(f.at)       FILTER (WHERE f.tag = 'reading') AS r_at
          FROM f
         GROUP BY f.v
        HAVING bool_or(f.tag = 'id')
    )
    SELECT g.v, v.lemma, e.exempt, g.can_m, g.can_r AND NOT e.exempt,
           g.m_ok, g.m_idk, g.m_at, g.r_ok, g.r_idk, g.r_tone, g.r_at
      FROM g
      JOIN dim_vocabulary v ON v.id = g.v
     CROSS JOIN LATERAL (SELECT calibration_placement_reading_exempt(v.lemma, p_word_language_id) AS exempt) e;
$$;

-- Remember that a word's meaning ('m') or reading ('r') question could not be built.
CREATE OR REPLACE FUNCTION public.calibration_level_skip(p_session_id uuid, p_kind text, p_vocab_id integer)
RETURNS void
LANGUAGE sql VOLATILE
SET search_path = public, pg_temp
AS $$
    WITH cur AS (
        SELECT CASE WHEN (result ->> 'since')::timestamptz > now() - interval '30 days' THEN result
                    ELSE jsonb_build_object('since', now(), 'm', '[]'::jsonb, 'r', '[]'::jsonb) END AS j
          FROM calibration_sessions WHERE id = p_session_id
    )
    UPDATE calibration_sessions s
       SET result = jsonb_set(cur.j, ARRAY[p_kind],
                              coalesce(cur.j -> p_kind, '[]'::jsonb) || to_jsonb(p_vocab_id))
      FROM cur
     WHERE s.id = p_session_id;
$$;

-- -----------------------------------------------------------------------------
-- The next question of a level. Re-sends the pending one when it belongs to the
-- level; drops it otherwise (the learner changed level). Words are drawn in
-- random order, so the answered share of a part-done level is a fair sample of
-- it; a half-answered word comes first.
--   p_since NULL  words never answered.
--   p_since set   a second round: the words whose latest answer before p_since
--                 was wrong, asked again (both questions).
-- Returns {item} | {exhausted: true} | {retry: true} (many unbuildable words in
-- a row; call again).
-- -----------------------------------------------------------------------------
CREATE OR REPLACE FUNCTION public.calibration_level_next(
    p_user_id uuid, p_session_id uuid, p_vocab_ids integer[], p_since timestamptz DEFAULT NULL)
RETURNS jsonb
LANGUAGE plpgsql VOLATILE SECURITY DEFINER
SET search_path = public, pg_temp
AS $$
DECLARE
    v_s       calibration_sessions%ROWTYPE;
    v_pending calibration_responses%ROWTYPE;
    v_out     jsonb;
    v_parts   record;
    v_def     record;
    v_pair    bigint;
    v_zipf    real;
    v_band    smallint;
    v_failed  integer := 0;
    c         record;
BEGIN
    SELECT * INTO v_s FROM calibration_sessions
     WHERE id = p_session_id AND user_id = p_user_id AND mode = 'level'
       FOR UPDATE;
    IF NOT FOUND THEN
        RAISE EXCEPTION 'level session not found' USING ERRCODE = 'P0002';
    END IF;
    IF p_vocab_ids IS NULL OR cardinality(p_vocab_ids) = 0 THEN
        RAISE EXCEPTION 'no words' USING ERRCODE = '22023';
    END IF;

    SELECT * INTO v_pending FROM calibration_responses
     WHERE session_id = p_session_id AND answered_at IS NULL
     ORDER BY id DESC LIMIT 1;
    IF FOUND THEN
        IF v_pending.anchor_vocab_id = ANY (p_vocab_ids) THEN
            RETURN jsonb_build_object('item',
                calibration_placement_item_payload(v_pending.id) || jsonb_build_object('resent', true));
        END IF;
        DELETE FROM calibration_responses WHERE session_id = p_session_id AND answered_at IS NULL;
    END IF;

    FOR c IN
        WITH now_w AS (
            SELECT * FROM calibration_level_words(p_user_id, v_s.word_language_id,
                                                  v_s.definition_language_id, p_vocab_ids)
        ),
        old_w AS (
            SELECT o.vocab_id
              FROM calibration_level_words(p_user_id, v_s.word_language_id,
                                           v_s.definition_language_id, p_vocab_ids, p_since) o
             WHERE p_since IS NOT NULL AND (o.m_ok IS FALSE OR o.r_ok IS FALSE)
        ),
        w AS (
            SELECT n.vocab_id, n.lemma, n.exempt,
                   n.can_m AND (n.m_at IS NULL OR n.m_at < p_since) AS need_m,
                   n.can_r AND (n.r_at IS NULL OR n.r_at < p_since) AS need_r,
                   CASE WHEN p_since IS NULL THEN n.m_at IS NOT NULL OR n.r_at IS NOT NULL
                        ELSE coalesce(n.m_at >= p_since, false) OR coalesce(n.r_at >= p_since, false)
                   END AS started
              FROM now_w n
             WHERE p_since IS NULL OR n.vocab_id IN (SELECT vocab_id FROM old_w)
        )
        SELECT * FROM w WHERE w.need_m OR w.need_r ORDER BY w.started DESC, random()
    LOOP
        SELECT frequency_rank, calibration_zipf_band(frequency_rank) INTO v_zipf, v_band
          FROM dim_vocabulary WHERE id = c.vocab_id;

        IF c.need_m THEN
            SELECT s.id, s.definition INTO v_def
              FROM calibration_anchor_pool p
              JOIN dim_word_senses s ON s.id = p.sense_id AND s.sense_rank = 1
             WHERE p.word_language_id = v_s.word_language_id
               AND p.definition_language_id = v_s.definition_language_id
               AND p.vocab_id = c.vocab_id AND p.has_embedding
               AND NOT EXISTS (SELECT 1 FROM calibration_anchor_blocklist b WHERE b.sense_id = p.sense_id)
             ORDER BY s.id LIMIT 1;
            SELECT * INTO v_parts FROM calibration_placement_meaning_parts(
                v_def.id, v_s.word_language_id, v_s.definition_language_id, c.lemma, v_def.definition);
            IF v_parts.status = 'ok' THEN
                v_out := calibration_placement_insert_item(
                    p_session_id, p_user_id, v_def.id, c.vocab_id, c.lemma, v_zipf, v_band,
                    'meaning', NULL, NULL, NULL, v_parts.sense_ids, v_parts.texts, NULL, 1, false, random());
                RETURN jsonb_build_object('item', v_out);
            END IF;
            PERFORM calibration_level_skip(p_session_id, 'm', c.vocab_id);
        END IF;

        IF c.need_r THEN
            -- A meaning answered in this session with no reading yet: pair with it,
            -- so finishing the word writes its evidence.
            SELECT m.id INTO v_pair FROM calibration_responses m
             WHERE m.session_id = p_session_id AND m.anchor_vocab_id = c.vocab_id
               AND m.item_kind = 'meaning' AND m.answered_at IS NOT NULL
               AND (p_since IS NULL OR m.answered_at >= p_since)
               AND NOT EXISTS (SELECT 1 FROM calibration_responses q
                                WHERE q.pair_response_id = m.id AND q.answered_at IS NOT NULL)
             ORDER BY m.id DESC LIMIT 1;
            v_out := calibration_placement_build_reading(
                p_session_id, p_user_id, v_s.word_language_id, c.vocab_id, c.lemma, v_zipf, v_band,
                v_pair, NULL, random());
            IF v_out IS NOT NULL THEN
                RETURN jsonb_build_object('item', v_out);
            END IF;
            PERFORM calibration_level_skip(p_session_id, 'r', c.vocab_id);
        END IF;

        v_failed := v_failed + 1;
        IF v_failed >= 40 THEN
            RETURN jsonb_build_object('retry', true);
        END IF;
    END LOOP;

    RETURN jsonb_build_object('exhausted', true);
END;
$$;

-- -----------------------------------------------------------------------------
-- Grade one answer. A right or wrong meaning is followed by the word's reading
-- question, with nothing revealed in between; when the word is complete, the
-- reveal is returned and the evidence is written (see header).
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

-- -----------------------------------------------------------------------------
-- Counts per level of a list. p_vocab_ids and p_level_idx are parallel arrays.
-- "can" = askable now, or already answered.
-- -----------------------------------------------------------------------------
CREATE OR REPLACE FUNCTION public.calibration_level_summary(
    p_user_id uuid, p_word_language_id smallint, p_definition_language_id smallint,
    p_vocab_ids integer[], p_level_idx smallint[])
RETURNS jsonb
LANGUAGE sql STABLE
SET search_path = public, pg_temp
AS $$
    WITH e AS (
        SELECT DISTINCT ON (u.v) u.v, u.l
          FROM unnest(p_vocab_ids, p_level_idx) AS u(v, l)
         ORDER BY u.v, u.l
    ),
    w AS (
        SELECT * FROM calibration_level_words(p_user_id, p_word_language_id,
                                              p_definition_language_id, p_vocab_ids)
    ),
    x AS (
        SELECT e.l, w.*,
               (w.can_m OR w.m_at IS NOT NULL) AS has_m,
               (w.can_r OR w.r_at IS NOT NULL) AS has_r
          FROM e JOIN w ON w.vocab_id = e.v
    ),
    g AS (
        SELECT x.l,
               jsonb_build_object(
                   'level_idx', x.l,
                   'words',     count(*),
                   'm_can',     count(*) FILTER (WHERE x.has_m),
                   'm_asked',   count(x.m_at),
                   'm_right',   count(*) FILTER (WHERE x.m_ok),
                   'm_idk',     count(*) FILTER (WHERE x.m_idk),
                   'r_can',     count(*) FILTER (WHERE x.has_r),
                   'r_asked',   count(x.r_at),
                   'r_right',   count(*) FILTER (WHERE x.r_ok),
                   'r_idk',     count(*) FILTER (WHERE x.r_idk),
                   'r_tone',    count(*) FILTER (WHERE x.r_tone),
                   'both',      count(*) FILTER (WHERE x.m_ok AND (x.r_ok OR x.exempt)),
                   'tested',    count(*) FILTER (WHERE x.m_at IS NOT NULL OR x.r_at IS NOT NULL),
                   'left',      count(*) FILTER (WHERE (x.can_m AND x.m_at IS NULL)
                                                    OR (x.can_r AND x.r_at IS NULL)),
                   'missed',    count(*) FILTER (WHERE x.m_ok IS FALSE OR x.r_ok IS FALSE),
                   'none',      count(*) FILTER (WHERE NOT x.has_m AND NOT x.has_r)) AS j
          FROM x
         GROUP BY x.l
    )
    SELECT coalesce(jsonb_agg(g.j ORDER BY g.l), '[]'::jsonb) FROM g;
$$;

-- Words of one level with a wrong latest answer, commonest first.
CREATE OR REPLACE FUNCTION public.calibration_level_missed(
    p_user_id uuid, p_word_language_id smallint, p_definition_language_id smallint,
    p_vocab_ids integer[], p_limit integer DEFAULT 50, p_offset integer DEFAULT 0)
RETURNS jsonb
LANGUAGE sql STABLE
SET search_path = public, pg_temp
AS $$
    WITH w AS (
        SELECT w.vocab_id, w.m_ok, w.r_ok, v.frequency_rank
          FROM calibration_level_words(p_user_id, p_word_language_id,
                                       p_definition_language_id, p_vocab_ids) w
          JOIN dim_vocabulary v ON v.id = w.vocab_id
         WHERE w.m_ok IS FALSE OR w.r_ok IS FALSE
    ),
    page AS (
        SELECT * FROM w ORDER BY frequency_rank DESC NULLS LAST, vocab_id
         LIMIT least(greatest(coalesce(p_limit, 50), 1), 100) OFFSET greatest(coalesce(p_offset, 0), 0)
    )
    SELECT jsonb_build_object(
        'total', (SELECT count(*) FROM w),
        'rows',  coalesce((SELECT jsonb_agg(jsonb_build_object(
                               'vocab_id', p.vocab_id, 'meaning', p.m_ok, 'reading', p.r_ok)
                               ORDER BY p.frequency_rank DESC NULLS LAST, p.vocab_id)
                             FROM page p), '[]'::jsonb));
$$;

-- What practice admission needs from level tests: the latest answer per word
-- since p_since, as {a2, a2r, ok}: {vocab_id: answered_at}. a2 = meaning
-- missed; a2r = reading missed with the meaning not missed; ok = neither (which
-- clears an older placement miss). One compact read: a level holds thousands of
-- answers, more than a table read returns.
CREATE OR REPLACE FUNCTION public.calibration_level_ledger(
    p_user_id uuid, p_word_language_id smallint, p_since timestamptz)
RETURNS jsonb
LANGUAGE sql STABLE
SET search_path = public, pg_temp
AS $$
    WITH ans AS (
        SELECT DISTINCT ON (r.anchor_vocab_id, r.item_kind)
               r.anchor_vocab_id AS v, r.item_kind AS k, r.is_correct AS ok, r.answered_at AS at
          FROM calibration_responses r
          JOIN calibration_sessions cs ON cs.id = r.session_id
         WHERE r.user_id = p_user_id AND r.answered_at >= p_since
           AND cs.mode = 'level' AND cs.word_language_id = p_word_language_id
         ORDER BY r.anchor_vocab_id, r.item_kind, r.answered_at DESC, r.id DESC
    ),
    w AS (
        SELECT ans.v, max(ans.at) AS at,
               bool_or(ans.ok) FILTER (WHERE ans.k = 'meaning') AS m,
               bool_or(ans.ok) FILTER (WHERE ans.k = 'reading') AS r
          FROM ans GROUP BY ans.v
    )
    SELECT jsonb_build_object(
        'a2',  coalesce(jsonb_object_agg(w.v, w.at) FILTER (WHERE w.m IS FALSE), '{}'::jsonb),
        'a2r', coalesce(jsonb_object_agg(w.v, w.at) FILTER (WHERE w.m IS NOT FALSE AND w.r IS FALSE), '{}'::jsonb),
        'ok',  coalesce(jsonb_object_agg(w.v, w.at) FILTER (WHERE w.m IS NOT FALSE AND w.r IS NOT FALSE), '{}'::jsonb))
      FROM w;
$$;

-- -----------------------------------------------------------------------------
-- Lock-down: service role only (migrations/CLAUDE.md, TASK-881)
-- -----------------------------------------------------------------------------
REVOKE ALL ON FUNCTION public.calibration_placement_candidates(uuid, uuid, smallint, smallint, smallint, integer) FROM PUBLIC, anon, authenticated;
REVOKE ALL ON FUNCTION public.calibration_level_words(uuid, smallint, smallint, integer[], timestamptz) FROM PUBLIC, anon, authenticated;
REVOKE ALL ON FUNCTION public.calibration_level_skip(uuid, text, integer) FROM PUBLIC, anon, authenticated;
REVOKE ALL ON FUNCTION public.calibration_level_next(uuid, uuid, integer[], timestamptz) FROM PUBLIC, anon, authenticated;
REVOKE ALL ON FUNCTION public.calibration_level_answer(uuid, uuid, bigint, smallint, integer) FROM PUBLIC, anon, authenticated;
REVOKE ALL ON FUNCTION public.calibration_level_summary(uuid, smallint, smallint, integer[], smallint[]) FROM PUBLIC, anon, authenticated;
REVOKE ALL ON FUNCTION public.calibration_level_missed(uuid, smallint, smallint, integer[], integer, integer) FROM PUBLIC, anon, authenticated;
REVOKE ALL ON FUNCTION public.calibration_level_ledger(uuid, smallint, timestamptz) FROM PUBLIC, anon, authenticated;

GRANT EXECUTE ON FUNCTION public.calibration_placement_candidates(uuid, uuid, smallint, smallint, smallint, integer) TO service_role;
GRANT EXECUTE ON FUNCTION public.calibration_level_words(uuid, smallint, smallint, integer[], timestamptz) TO service_role;
GRANT EXECUTE ON FUNCTION public.calibration_level_skip(uuid, text, integer) TO service_role;
GRANT EXECUTE ON FUNCTION public.calibration_level_next(uuid, uuid, integer[], timestamptz) TO service_role;
GRANT EXECUTE ON FUNCTION public.calibration_level_answer(uuid, uuid, bigint, smallint, integer) TO service_role;
GRANT EXECUTE ON FUNCTION public.calibration_level_summary(uuid, smallint, smallint, integer[], smallint[]) TO service_role;
GRANT EXECUTE ON FUNCTION public.calibration_level_missed(uuid, smallint, smallint, integer[], integer, integer) TO service_role;
GRANT EXECUTE ON FUNCTION public.calibration_level_ledger(uuid, smallint, timestamptz) TO service_role;

COMMIT;

-- Validation outside the exclusive-lock window.
ALTER TABLE public.calibration_sessions VALIDATE CONSTRAINT calibration_sessions_mode_chk;
