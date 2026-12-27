-- ============================================================================
-- Word check: a wrong option can no longer be a meaning of the word shown
-- Status: applied live 2026-12-27 01:06 UTC. ADR-090.
-- ============================================================================
--
-- WHY
--   semantic_distractors() returned the NEAREST senses under cosine 0.77. That close, the neighbours are
--   synonyms: 了解 was offered 知道 "to know; to understand something" (0.73), 改性 "to modify" was offered
--   改成, 改用 and 修更 (0.74-0.76), 抜く "to pull out" was offered 取り出す "to take out" (0.74). In a random
--   sample read by hand on 2026-12-26 about half of the questions had a second defensible answer.
--
-- WHAT
--   1. Bands: cos_max 0.50 (en 0.45), cos_min 0.30 (en 0.25). Options stay in the word's wider subject area.
--   2. semantic_distractors(): the ceiling holds against EVERY sense of the word, not only the asked one; a
--      foil may not share a gloss, a content word of a gloss, or a Chinese character with the word; foils
--      of the word's own part of speech come first. Same signature apart from the default of p_pool.
--   3. calibration_cache_distractors_chunk() gains p_rebuild_before, to replace cached rows in place.
--
-- AFTER APPLYING: rebuild the cached options (45,357 definition rows on 2026-12-26). Until a row is rebuilt
-- its old options are served. 48 Japanese words (of 6,539) have cached options but no vector: they get none,
-- and leave the word check until they are embedded:
--   PYTHONPATH=. python scripts/build_calibration_distractor_cache.py \
--       --mode definition --rebuild-before <time this was applied, ISO> --apply
-- ============================================================================

BEGIN;

UPDATE public.dim_distractor_bands
   SET cos_min = CASE WHEN word_language_id = 2 THEN 0.25 ELSE 0.30 END,
       cos_max = CASE WHEN word_language_id = 2 THEN 0.45 ELSE 0.50 END,
       notes   = coalesce(notes, '') || ' | 2026-12-26 (ADR-090): cos_max lowered from ' || cos_max
                 || ', cos_min from ' || cos_min || ': above 0.5 the neighbours are synonyms';

COMMENT ON TABLE public.dim_distractor_bands IS
  'Per (word language, definition language) cosine band for semantic_distractors(). Above cos_max a neighbour is often '
  'a synonym, that is a second right answer; below cos_min it is unrelated. Read from samples, ADR-090.';

CREATE OR REPLACE FUNCTION public.definition_gloss_words(p_definition text)
RETURNS text[]
LANGUAGE sql
IMMUTABLE
PARALLEL SAFE
SET search_path = public, pg_temp
AS $function$
    SELECT tsvector_to_array(to_tsvector('pg_catalog.english',
               array_to_string(definition_head_glosses(p_definition), ' ; ')));
$function$;

COMMENT ON FUNCTION public.definition_gloss_words(text) IS
  'The stemmed content words of a definition''s head glosses ("to change into; to turn" -> chang, turn). For Chinese and '
  'Japanese definitions, which have no spaces, a word is a whole run of text between punctuation marks.';

REVOKE ALL ON FUNCTION public.definition_gloss_words(text) FROM PUBLIC, anon, authenticated;
GRANT EXECUTE ON FUNCTION public.definition_gloss_words(text) TO service_role;

CREATE OR REPLACE FUNCTION public.semantic_distractors(
    p_sense_id integer, p_word_language_id smallint, p_definition_language_id smallint,
    p_count integer DEFAULT 3, p_cos_min real DEFAULT NULL::real, p_cos_max real DEFAULT NULL::real,
    p_freq_band real DEFAULT 1.0, p_definition_level text DEFAULT 'standard'::text,
    p_pool integer DEFAULT 300, p_exclude_stem_variants boolean DEFAULT true)
 RETURNS TABLE(out_sense_id integer, out_vocab_id integer, out_lemma text, out_definition text,
               out_similarity real, out_frequency real, out_frequency_delta real, out_freq_tier smallint)
 LANGUAGE plpgsql
 STABLE SECURITY DEFINER
 SET search_path TO 'public', 'pg_temp'
 SET plan_cache_mode TO 'force_custom_plan'
AS $function$
DECLARE
    v_embedding       halfvec(512);
    v_vocab_id        integer;
    v_lemma           text;
    v_zipf            real;
    v_pos             text;
    v_ideographs      text;
    v_sense_vectors   halfvec(512)[];
    v_glosses         text[];
    v_gloss_words     text[];
    v_cos_min         real;
    v_cos_max         real;
    v_pool            integer;
BEGIN
    IF auth.role() NOT IN ('authenticated', 'service_role') THEN
        RAISE EXCEPTION 'Authentication required' USING ERRCODE = '42501';
    END IF;
    v_pool := LEAST(GREATEST(COALESCE(p_pool, 300), p_count * 10), 500);
    -- The anchor row is the one the learner reads; its vector is its native standard twin's.
    SELECT sense_embedding(s.id), s.vocab_id, v.lemma, v.frequency_rank, v.part_of_speech
      INTO v_embedding, v_vocab_id, v_lemma, v_zipf, v_pos
      FROM dim_word_senses s
      JOIN dim_vocabulary v ON v.id = s.vocab_id
     WHERE s.id = p_sense_id;
    IF v_embedding IS NULL THEN
        RETURN;
    END IF;
    -- The learner is shown the word, not the sense: a meaning of ANY of its senses would be right.
    SELECT array_agg(s.embedding) INTO v_sense_vectors
      FROM dim_word_senses s
     WHERE s.vocab_id = v_vocab_id AND s.embedding IS NOT NULL;
    SELECT array_agg(DISTINCT g), array_agg(DISTINCT w)
      INTO v_glosses, v_gloss_words
      FROM dim_word_senses s
      LEFT JOIN LATERAL unnest(definition_head_glosses(s.definition)) g ON true
      LEFT JOIN LATERAL unnest(definition_gloss_words(s.definition)) w ON true
     WHERE s.vocab_id = v_vocab_id
       AND s.definition_language_id = p_definition_language_id;
    v_ideographs := regexp_replace(v_lemma, '[^㐀-䶿一-鿿]', '', 'g');
    IF p_cos_min IS NULL OR p_cos_max IS NULL THEN
        SELECT b.cos_min, b.cos_max
          INTO v_cos_min, v_cos_max
          FROM dim_distractor_bands b
         WHERE b.word_language_id       = p_word_language_id
           AND b.definition_language_id = p_definition_language_id;
    END IF;
    v_cos_min := COALESCE(p_cos_min, v_cos_min, 0.30);
    v_cos_max := COALESCE(p_cos_max, v_cos_max, 0.50);
    RETURN QUERY
    WITH pool AS (
        -- Exact nearest-neighbour scan over the word language's native standard rows,
        -- the only rows that carry a vector (btree idx_dim_word_senses_wl_dl_level
        -- narrows to them; top-N heapsort). (2) The ceiling is applied here, before the
        -- LIMIT: a common word has hundreds of neighbours above it.
        SELECT c.vocab_id,
               c.sense_rank,
               c.embedding,
               (1 - (c.embedding <=> v_embedding))::real AS similarity
          FROM dim_word_senses c
         WHERE c.word_language_id       = p_word_language_id
           AND c.definition_language_id = p_word_language_id
           AND c.definition_level       = 'standard'
           AND c.embedding IS NOT NULL
           AND c.embedding <=> v_embedding BETWEEN 1 - v_cos_max AND 1 - v_cos_min
         ORDER BY c.embedding <=> v_embedding
         LIMIT v_pool
    ),
    shown AS (
        -- (4) the row of each neighbouring sense that the learner reads: requested
        -- definition language and level (uq_sense_def_level).
        SELECT t.id,
               t.vocab_id,
               t.definition,
               p.embedding,
               p.similarity
          FROM pool p
          JOIN dim_word_senses t
            ON t.vocab_id               = p.vocab_id
           AND t.sense_rank             = p.sense_rank
           AND t.definition_language_id = p_definition_language_id
           AND t.definition_level       = p_definition_level
    ),
    filtered AS (
        SELECT p.id,
               p.vocab_id,
               v.lemma,
               p.definition,
               p.similarity,
               (v.part_of_speech IS NOT DISTINCT FROM v_pos) AS same_pos,
               v.frequency_rank AS zipf,
               CASE
                   WHEN v_zipf IS NULL OR v.frequency_rank IS NULL THEN NULL
                   ELSE abs(v.frequency_rank - v_zipf)
               END::real AS zipf_delta
          FROM shown p
          JOIN dim_vocabulary v ON v.id = p.vocab_id
         WHERE p.vocab_id <> v_vocab_id                                  -- (1) siblings
           -- (2) not close to another sense of the word either
           AND NOT EXISTS (SELECT 1 FROM unnest(v_sense_vectors) h
                            WHERE p.embedding <=> h < 1 - v_cos_max)
           AND btrim(p.definition) <> btrim(v_lemma)
           -- (5) morphological variants of the anchor lemma
           AND NOT (
                 p_exclude_stem_variants
                 AND shared_prefix_len(v.lemma, v_lemma) >= 4
                 AND shared_prefix_len(v.lemma, v_lemma)
                     >= 0.6 * least(length(v.lemma), length(v_lemma))
               )
           -- (6) shares a gloss, or a content word of one, with any sense of the word
           AND NOT (definition_head_glosses(p.definition) && coalesce(v_glosses, '{}'))
           AND NOT (definition_gloss_words(p.definition) && coalesce(v_gloss_words, '{}'))
           -- (7) shares a character with the word (大事 / 大切, 改性 / 改成)
           AND (v_ideographs = '' OR v.lemma !~ ('[' || v_ideographs || ']'))
    ),
    tiered AS (
        SELECT f.*,
               CASE                                                      -- (3) soft key
                   WHEN f.zipf_delta IS NULL              THEN 1::smallint
                   WHEN f.zipf_delta <= p_freq_band       THEN 0::smallint
                   WHEN f.zipf_delta <= p_freq_band * 2   THEN 1::smallint
                   ELSE                                        2::smallint
               END AS freq_tier
          FROM filtered f
    ),
    per_word AS (
        SELECT DISTINCT ON (t.vocab_id) t.*
          FROM tiered t
         ORDER BY t.vocab_id, t.freq_tier, t.similarity DESC
    ),
    per_text AS (
        SELECT DISTINCT ON (lower(btrim(w.definition))) w.*
          FROM per_word w
         ORDER BY lower(btrim(w.definition)), w.same_pos DESC, w.freq_tier, w.similarity DESC
    )
    SELECT r.id, r.vocab_id, r.lemma, r.definition,
           r.similarity, r.zipf, r.zipf_delta, r.freq_tier
      FROM per_text r
     -- Same part of speech first: "to ..." must not stand out among three nouns.
     ORDER BY r.same_pos DESC, r.freq_tier, r.similarity DESC
     LIMIT GREATEST(p_count, 1);
END;
$function$;

REVOKE ALL ON FUNCTION public.semantic_distractors(
    integer, smallint, smallint, integer, real, real, real, text, integer, boolean)
    FROM PUBLIC, anon, authenticated;
GRANT EXECUTE ON FUNCTION public.semantic_distractors(
    integer, smallint, smallint, integer, real, real, real, text, integer, boolean)
    TO service_role;

DROP FUNCTION IF EXISTS public.calibration_cache_distractors_chunk(smallint, smallint, text, integer);

CREATE OR REPLACE FUNCTION public.calibration_cache_distractors_chunk(
    p_word_language_id       smallint,
    p_definition_language_id smallint,
    p_mode                   text    DEFAULT 'definition',
    p_batch                  integer DEFAULT 25,
    p_rebuild_before         timestamptz DEFAULT NULL
)
RETURNS TABLE(anchors_processed integer, anchors_filled integer, anchors_short integer)
LANGUAGE plpgsql
VOLATILE
SECURITY DEFINER
SET search_path TO 'public', 'pg_temp'
SET statement_timeout TO '600s'
AS $function$
DECLARE
    v_anchor    record;
    v_rows      integer;
    v_processed integer := 0;
    v_filled    integer := 0;
    v_short     integer := 0;
    v_batch     integer := LEAST(GREATEST(COALESCE(p_batch, 25), 1), 200);
BEGIN
    IF auth.role() <> 'service_role' THEN
        RAISE EXCEPTION 'service_role required' USING ERRCODE = '42501';
    END IF;

    FOR v_anchor IN
        SELECT p.sense_id
          FROM calibration_anchor_pool p
         WHERE p.word_language_id       = p_word_language_id
           AND p.definition_language_id = p_definition_language_id
           AND (CASE WHEN p_mode = 'pronunciation' THEN p.has_pronunciation
                     ELSE p.has_embedding END)
           AND NOT EXISTS (SELECT 1 FROM calibration_distractor_cache c
                            WHERE c.mode = p_mode
                              AND c.anchor_sense_id = p.sense_id
                              AND (p_rebuild_before IS NULL OR c.built_at >= p_rebuild_before))
           AND NOT EXISTS (SELECT 1 FROM calibration_distractor_cache_misses m
                            WHERE m.mode = p_mode
                              AND m.anchor_sense_id = p.sense_id
                              AND (p_rebuild_before IS NULL OR m.attempted_at >= p_rebuild_before))
         ORDER BY p.sense_id
         LIMIT v_batch
    LOOP
        -- Replaced in one transaction: a question built meanwhile still reads the old options.
        DELETE FROM calibration_distractor_cache c
         WHERE c.mode = p_mode AND c.anchor_sense_id = v_anchor.sense_id;
        v_rows := calibration_fill_distractor_cache(
            v_anchor.sense_id, p_word_language_id, p_definition_language_id, p_mode);
        v_processed := v_processed + 1;

        IF v_rows >= 3 THEN
            v_filled := v_filled + 1;
        ELSE
            v_short := v_short + 1;
            INSERT INTO calibration_distractor_cache_misses (
                mode, anchor_sense_id, rows_found)
            VALUES (p_mode, v_anchor.sense_id, LEAST(v_rows, 32767)::smallint)
            ON CONFLICT (mode, anchor_sense_id)
            DO UPDATE SET rows_found = EXCLUDED.rows_found,
                          attempted_at = now();
        END IF;
    END LOOP;

    RETURN QUERY SELECT v_processed, v_filled, v_short;
END;
$function$;

COMMENT ON FUNCTION public.calibration_cache_distractors_chunk(smallint, smallint, text, integer, timestamptz) IS
'Fills the distractor cache for up to p_batch not-yet-tried anchors of one language pair and mode. Call
repeatedly until anchors_processed is 0. p_rebuild_before: also redo rows built (and misses attempted) before
that time. An anchor that cannot be filled is recorded in calibration_distractor_cache_misses.';

REVOKE ALL ON FUNCTION public.calibration_cache_distractors_chunk(smallint, smallint, text, integer, timestamptz) FROM PUBLIC, anon, authenticated;
GRANT EXECUTE ON FUNCTION public.calibration_cache_distractors_chunk(smallint, smallint, text, integer, timestamptz) TO service_role;

COMMIT;
