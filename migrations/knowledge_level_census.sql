-- =============================================================================
-- knowledge_level_census.sql  (TASK-1401; ADR-096)
-- =============================================================================
-- Level-test answers in the vocabulary estimate. A word answered in a level test is
-- measured, so it is counted directly; the check's sample estimates only the other
-- words of the frame. This function supplies both counts.
--
-- knowledge_level_census(p_user_id, p_language_id, p_definition_language_id,
--                        p_instrument, p_as_of = now(), p_window_days = 180) -> jsonb
--   NULL when no level-tested word is in the frame F(L, D). Else, seven rows each,
--   band 1 first, [n, s "I don't know", c right] like knowledge_calibration_inputs:
--   census   the latest level-test meaning answer per word (D, window), by the
--            frame's band (rank-1 pool word, has_embedding, not blocklisted).
--   overlap  the estimate's sample answers (same rows as knowledge_calibration_inputs
--            picks for p_instrument) that are on census words, by the sample's band;
--            the estimator takes them out of the sample.
--   p_instrument: 'meaning_bare_v1' (placement sample) or NULL (check sample).
--
-- Read-only, additive: no table or existing function changes.
-- REQUIRES: calibration_level_test.sql applied.
-- REQUIRES USER APPROVAL TO APPLY LIVE. Apply BEFORE deploying the app code.
-- Rollback: migrations/knowledge_level_census_rollback.sql.
-- =============================================================================

CREATE OR REPLACE FUNCTION public.knowledge_level_census(
    p_user_id uuid,
    p_language_id smallint,
    p_definition_language_id smallint,
    p_instrument text DEFAULT NULL,
    p_as_of timestamptz DEFAULT now(),
    p_window_days integer DEFAULT 180)
RETURNS jsonb
LANGUAGE sql
STABLE
SECURITY INVOKER
SET search_path = public, pg_temp
AS $$
WITH level_answers AS (
    SELECT DISTINCT ON (r.anchor_vocab_id)
           r.anchor_vocab_id AS v, r.anchor_sense_id AS sense, r.is_correct AS ok,
           r.chosen_position IS NULL AS idk
      FROM calibration_sessions cs
      JOIN calibration_responses r ON r.session_id = cs.id
     WHERE cs.user_id = p_user_id AND cs.word_language_id = p_language_id
       AND cs.definition_language_id = p_definition_language_id AND cs.mode = 'level'
       AND r.item_kind = 'meaning'
       AND r.answered_at > p_as_of - make_interval(days => p_window_days)
       AND r.answered_at <= p_as_of
     ORDER BY r.anchor_vocab_id, r.answered_at DESC, r.id DESC
),
measured AS (
    SELECT a.v, a.ok, a.idk, p.zipf_band AS b
      FROM level_answers a
      JOIN calibration_anchor_pool p
        ON p.word_language_id = p_language_id
       AND p.definition_language_id = p_definition_language_id
       AND p.sense_id = a.sense AND p.has_embedding
     WHERE NOT EXISTS (SELECT 1 FROM calibration_anchor_blocklist bl WHERE bl.sense_id = p.sense_id)
),
sample AS (
    SELECT DISTINCT ON (r.anchor_vocab_id)
           r.anchor_vocab_id AS v, r.zipf_band AS b, r.is_correct AS ok,
           r.chosen_sense_id IS NULL AS idk
      FROM calibration_sessions cs
      JOIN calibration_responses r ON r.session_id = cs.id
      JOIN dim_word_senses s ON s.id = r.anchor_sense_id AND s.sense_rank = 1
     WHERE cs.user_id = p_user_id AND cs.word_language_id = p_language_id
       AND cs.definition_language_id = p_definition_language_id
       AND r.probe_kind IS NULL
       AND r.answered_at > p_as_of - make_interval(days => p_window_days)
       AND r.answered_at <= p_as_of
       AND CASE WHEN p_instrument = 'meaning_bare_v1' THEN r.instrument = 'meaning_bare_v1'
                ELSE r.instrument IS NULL AND cs.mode = 'definition' END
     ORDER BY r.anchor_vocab_id, r.answered_at DESC, r.id DESC
),
census_bands AS (
    SELECT g.b, jsonb_build_array(count(m.v), count(m.v) FILTER (WHERE m.idk),
                                  count(m.v) FILTER (WHERE m.ok)) AS x
      FROM generate_series(1, 7) AS g(b) LEFT JOIN measured m ON m.b = g.b
     GROUP BY g.b
),
overlap_bands AS (
    SELECT g.b, jsonb_build_array(count(o.v), count(o.v) FILTER (WHERE o.idk),
                                  count(o.v) FILTER (WHERE o.ok)) AS x
      FROM generate_series(1, 7) AS g(b)
      LEFT JOIN (SELECT s.* FROM sample s WHERE s.v IN (SELECT m.v FROM measured m)) o ON o.b = g.b
     GROUP BY g.b
)
SELECT CASE WHEN EXISTS (SELECT 1 FROM measured) THEN jsonb_build_object(
    'census',  (SELECT jsonb_agg(c.x ORDER BY c.b) FROM census_bands c),
    'overlap', (SELECT jsonb_agg(o.x ORDER BY o.b) FROM overlap_bands o)) END;
$$;

REVOKE ALL ON FUNCTION public.knowledge_level_census(uuid, smallint, smallint, text, timestamptz, integer)
  FROM PUBLIC, anon, authenticated;
GRANT EXECUTE ON FUNCTION public.knowledge_level_census(uuid, smallint, smallint, text, timestamptz, integer)
  TO service_role;
