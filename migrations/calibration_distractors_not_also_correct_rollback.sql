-- Rollback of calibration_distractors_not_also_correct.sql: the previous functions and bands.
-- Then rebuild the cached options with the old rule. This chunk function has no p_rebuild_before, so clear first:
--   DELETE FROM calibration_distractor_cache WHERE mode = 'definition';   -- the placement has no words meanwhile
--   PYTHONPATH=. python scripts/build_calibration_distractor_cache.py --mode definition --apply

BEGIN;

UPDATE public.dim_distractor_bands b
   SET cos_min = o.lo, cos_max = 0.77, notes = split_part(b.notes, ' | 2026-12-26 (ADR-090)', 1)
  FROM (VALUES (1, 0.445), (2, 0.366), (3, 0.463)) AS o(w, lo)
 WHERE b.word_language_id = o.w;

CREATE OR REPLACE FUNCTION public.semantic_distractors(
    p_sense_id integer, p_word_language_id smallint, p_definition_language_id smallint,
    p_count integer DEFAULT 3, p_cos_min real DEFAULT NULL::real, p_cos_max real DEFAULT NULL::real,
    p_freq_band real DEFAULT 1.0, p_definition_level text DEFAULT 'standard'::text,
    p_pool integer DEFAULT 100, p_exclude_stem_variants boolean DEFAULT true)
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
    v_anchor_glosses  text[];
    v_cos_min         real;
    v_cos_max         real;
    v_pool            integer;
BEGIN
    IF auth.role() NOT IN ('authenticated', 'service_role') THEN
        RAISE EXCEPTION 'Authentication required' USING ERRCODE = '42501';
    END IF;
    v_pool := LEAST(GREATEST(COALESCE(p_pool, 100), p_count * 10), 200);
    -- The anchor row is the one the learner reads (its definition feeds the synonym
    -- guard); its vector is its native standard twin's.
    SELECT sense_embedding(s.id), s.vocab_id, v.lemma, v.frequency_rank,
           definition_head_glosses(s.definition)
      INTO v_embedding, v_vocab_id, v_lemma, v_zipf, v_anchor_glosses
      FROM dim_word_senses s
      JOIN dim_vocabulary v ON v.id = s.vocab_id
     WHERE s.id = p_sense_id;
    IF v_embedding IS NULL THEN
        RETURN;
    END IF;
    IF p_cos_min IS NULL OR p_cos_max IS NULL THEN
        SELECT b.cos_min, b.cos_max
          INTO v_cos_min, v_cos_max
          FROM dim_distractor_bands b
         WHERE b.word_language_id       = p_word_language_id
           AND b.definition_language_id = p_definition_language_id;
    END IF;
    v_cos_min := COALESCE(p_cos_min, v_cos_min, 0.40);
    v_cos_max := COALESCE(p_cos_max, v_cos_max, 0.75);
    RETURN QUERY
    WITH pool AS (
        -- Exact nearest-neighbour scan over the word language's native standard rows,
        -- the only rows that carry a vector (btree idx_dim_word_senses_wl_dl_level
        -- narrows to them; top-N heapsort).
        SELECT c.vocab_id,
               c.sense_rank,
               (1 - (c.embedding <=> v_embedding))::real AS similarity
          FROM dim_word_senses c
         WHERE c.word_language_id       = p_word_language_id
           AND c.definition_language_id = p_word_language_id
           AND c.definition_level       = 'standard'
           AND c.embedding IS NOT NULL
         ORDER BY c.embedding <=> v_embedding
         LIMIT v_pool
    ),
    shown AS (
        -- (4) the row of each neighbouring sense that the learner reads: requested
        -- definition language and level (uq_sense_def_level).
        SELECT t.id,
               t.vocab_id,
               t.definition,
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
               v.frequency_rank AS zipf,
               CASE
                   WHEN v_zipf IS NULL OR v.frequency_rank IS NULL THEN NULL
                   ELSE abs(v.frequency_rank - v_zipf)
               END::real AS zipf_delta
          FROM shown p
          JOIN dim_vocabulary v ON v.id = p.vocab_id
         WHERE p.vocab_id <> v_vocab_id                                  -- (1) siblings
           AND p.similarity >= v_cos_min                                 -- (2) measured floor
           AND p.similarity <= v_cos_max
           AND btrim(p.definition) <> btrim(v_lemma)
           -- (5) morphological variants of the anchor lemma
           AND NOT (
                 p_exclude_stem_variants
                 AND shared_prefix_len(v.lemma, v_lemma) >= 4
                 AND shared_prefix_len(v.lemma, v_lemma)
                     >= 0.6 * least(length(v.lemma), length(v_lemma))
               )
           -- (6) shares a head gloss with the right answer: a synonym, so an
           -- also-correct option.
           AND NOT (definition_head_glosses(p.definition) && v_anchor_glosses)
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
         ORDER BY lower(btrim(w.definition)), w.freq_tier, w.similarity DESC
    )
    SELECT r.id, r.vocab_id, r.lemma, r.definition,
           r.similarity, r.zipf, r.zipf_delta, r.freq_tier
      FROM per_text r
     ORDER BY r.freq_tier, r.similarity DESC
     LIMIT GREATEST(p_count, 1);
END;
$function$;

REVOKE ALL ON FUNCTION public.semantic_distractors(
    integer, smallint, smallint, integer, real, real, real, text, integer, boolean)
    FROM PUBLIC, anon, authenticated;
GRANT EXECUTE ON FUNCTION public.semantic_distractors(
    integer, smallint, smallint, integer, real, real, real, text, integer, boolean)
    TO service_role;

DROP FUNCTION IF EXISTS public.definition_gloss_words(text);

DROP FUNCTION IF EXISTS public.calibration_cache_distractors_chunk(smallint, smallint, text, integer, timestamptz);

CREATE OR REPLACE FUNCTION public.calibration_cache_distractors_chunk(
    p_word_language_id       smallint,
    p_definition_language_id smallint,
    p_mode                   text    DEFAULT 'definition',
    p_batch                  integer DEFAULT 25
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
                              AND c.anchor_sense_id = p.sense_id)
           AND NOT EXISTS (SELECT 1 FROM calibration_distractor_cache_misses m
                            WHERE m.mode = p_mode
                              AND m.anchor_sense_id = p.sense_id)
         ORDER BY p.sense_id
         LIMIT v_batch
    LOOP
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

REVOKE ALL ON FUNCTION public.calibration_cache_distractors_chunk(smallint, smallint, text, integer) FROM PUBLIC, anon, authenticated;
GRANT EXECUTE ON FUNCTION public.calibration_cache_distractors_chunk(smallint, smallint, text, integer) TO service_role;

COMMIT;
