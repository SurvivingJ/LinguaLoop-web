-- =============================================================================
-- get_quiz_distractors_shuffle_headwords.sql  (database audit 2026-12-22, S4)
-- =============================================================================
-- The wrong options of a word quiz were picked by reading every eligible sense of
-- the language (zh: 20,781 rows, 5,800 pages of dim_word_senses) to keep three.
-- Now the headwords are shuffled first and senses are looked up one at a time until
-- enough are found: about 530 pages, no new index. Live timings 2026-12-22, first
-- call on a new connection 500-960 ms before, 77 ms after; warm 66 ms and 37 ms.
--
-- Unchanged: which words are eligible, same part of speech first then random, the
-- cap of 10, columns, auth check and grants. (The "headword with several eligible
-- senses is picked more often" note of the previous version cannot occur: the
-- unique key uq_sense_def_level allows one such sense per headword.)
--
-- STATUS: APPLIED to the live project 2026-12-22 (20261222123633).
-- Rollback: re-run archive/get_quiz_distractors_sample_ids_first.sql.
-- =============================================================================

BEGIN;

CREATE OR REPLACE FUNCTION public.get_quiz_distractors(
    p_sense_id                integer,
    p_language_id             smallint,
    p_count                   integer  DEFAULT 3,
    p_definition_language_id  smallint DEFAULT NULL
) RETURNS TABLE(out_definition text, out_lemma text)
LANGUAGE plpgsql
SECURITY DEFINER
SET search_path = public, pg_temp
AS $$
DECLARE
    v_def_lang smallint := COALESCE(p_definition_language_id, p_language_id);
    v_vocab_id integer;
    v_pos      text;
    v_same_tags text[];
BEGIN
    IF auth.role() NOT IN ('authenticated', 'service_role') THEN
        RAISE EXCEPTION 'Authentication required' USING ERRCODE = '42501';
    END IF;

    SELECT dws.vocab_id, public.pos_class(dv.part_of_speech)
      INTO v_vocab_id, v_pos
      FROM dim_word_senses dws JOIN dim_vocabulary dv ON dv.id = dws.vocab_id
     WHERE dws.id = p_sense_id;

    -- The raw part-of-speech tags of this language that fall in the asked
    -- word's class, worked out once instead of calling pos_class on every row.
    -- MATERIALIZED keeps the planner from pushing the pos_class test below the
    -- DISTINCT, which would put the per-row calls back.
    WITH tags AS MATERIALIZED (
        SELECT DISTINCT dv.part_of_speech AS tag
          FROM dim_vocabulary dv
         WHERE dv.language_id = p_language_id
    )
    SELECT array_agg(t.tag) INTO v_same_tags
      FROM tags t
     WHERE v_pos <> '' AND public.pos_class(t.tag) = v_pos;

    -- Shuffle the headwords (same part of speech first) and look each one's sense
    -- up in that order until p_count are found. uq_sense_def_level allows one
    -- rank-1 standard sense per headword and definition language, so every
    -- eligible headword is equally likely, as before. The LIMIT 1 keeps the
    -- planner on one index lookup per headword.
    RETURN QUERY
    WITH words AS MATERIALIZED (
        SELECT dv.id, dv.lemma,
               COALESCE(dv.part_of_speech = ANY (v_same_tags), false) AS same_pos,
               random() AS r
          FROM dim_vocabulary dv
         WHERE dv.language_id = p_language_id
           AND dv.id IS DISTINCT FROM v_vocab_id
    )
    SELECT s.definition, w.lemma
      FROM (SELECT * FROM words ORDER BY same_pos DESC, r) w
     CROSS JOIN LATERAL (
           SELECT dws.definition
             FROM dim_word_senses dws
            WHERE dws.vocab_id = w.id
              AND dws.definition_language_id = v_def_lang
              AND dws.definition_level = 'standard'
              AND dws.sense_rank = 1
            LIMIT 1
     ) s
     ORDER BY w.same_pos DESC, w.r
     LIMIT GREATEST(LEAST(p_count, 10), 0);
END;
$$;

REVOKE ALL ON FUNCTION public.get_quiz_distractors(integer, smallint, integer, smallint)
    FROM PUBLIC, anon, authenticated;
GRANT EXECUTE ON FUNCTION public.get_quiz_distractors(integer, smallint, integer, smallint)
    TO service_role;

COMMENT ON FUNCTION public.get_quiz_distractors(integer, smallint, integer, smallint) IS
    'Word-quiz wrong options: same part of speech first, each with its own headword so the '
    'caller can hide it. See migrations/get_quiz_distractors_shuffle_headwords.sql.';

COMMIT;
