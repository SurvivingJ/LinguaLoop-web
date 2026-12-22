-- =============================================================================
-- knowledge_report_path.sql  —  the two reads behind the goal-path layout of "My vocabulary"
-- Spec: wiki/features/knowledge-report.tech.md §2.8, §6.1; ADR-054.
--
--   knowledge_list_buckets(user, language, vocab_ids[], level_idx[]) -> {"levels":[...]}
--     Per exam-list level: how many of its dictionary words are rated known, seen but not rated
--     known, or have no evidence. The list itself is a file in Storage
--     (services/vocabulary/word_lists.py); Python passes one (vocab_id, level) pair per entry.
--     rated_known is the same rule as knowledge_report_summary's (report tech §2.4).
--   knowledge_report_activity(user, language, days, as_of) -> {"hours":[[hour, checks, wrong]]}
--     Direct checks (first-try exercise attempts and word quiz answers) per UTC hour, so the page
--     can group them into the learner's own days and weeks.
--
-- STABLE, SECURITY INVOKER, service role only. Catalog only (two functions).
-- Idempotent. REQUIRES USER APPROVAL TO APPLY LIVE.
-- Rollback: migrations/knowledge_report_path_rollback.sql.
-- =============================================================================

BEGIN;

CREATE OR REPLACE FUNCTION public.knowledge_list_buckets(
    p_user_id uuid,
    p_language_id smallint,
    p_vocab_ids integer[],
    p_level_idx smallint[])
RETURNS jsonb
LANGUAGE plpgsql
STABLE
SECURITY INVOKER
SET search_path = public, pg_temp
AS $$
BEGIN
    -- unnest(a, b) pads the shorter array with NULLs, which would miscount silently.
    IF coalesce(array_length(p_vocab_ids, 1), 0) <> coalesce(array_length(p_level_idx, 1), 0) THEN
        RAISE EXCEPTION 'list_arrays_mismatch';
    END IF;
    RETURN (
        WITH it AS (
            SELECT t.vocab_id, t.level_idx
              FROM unnest(p_vocab_ids, p_level_idx) AS t(vocab_id, level_idx)
        ), r AS (
            SELECT s.vocab_id, s.sense_rank, k.sense_id, k.p_known, k.status,
                   coalesce(k.evidence_count, 0) AS evidence_count,
                   coalesce(k.word_test_correct, 0) AS wc, coalesce(k.word_test_wrong, 0) AS ww,
                   k.last_evidence_at
              FROM user_vocabulary_knowledge k
              JOIN dim_word_senses s ON s.id = k.sense_id
             WHERE k.user_id = p_user_id AND k.language_id = p_language_id
        ), m AS (
            SELECT r.vocab_id,
                   coalesce(sum(r.wc) > sum(r.ww)
                            AND (array_agg(r.p_known ORDER BY r.last_evidence_at DESC NULLS LAST,
                                                             r.evidence_count DESC, r.sense_id))[1] >= 0.75
                            AND NOT bool_or(r.status = 'user_marked_unknown'), false) AS rated_known
              FROM r
             WHERE r.sense_rank = 1
             GROUP BY r.vocab_id
        ), o AS (
            SELECT DISTINCT r.vocab_id FROM r WHERE r.sense_rank >= 2
        )
        SELECT jsonb_build_object('levels', coalesce(jsonb_agg(jsonb_build_object(
                   'level_idx', x.level_idx, 'in_dictionary', x.n, 'rated_known', x.known,
                   'seen_not_rated', x.seen, 'no_evidence', x.none,
                   'other_meaning_only', x.other) ORDER BY x.level_idx), '[]'::jsonb))
          FROM (SELECT it.level_idx,
                       count(*) AS n,
                       count(*) FILTER (WHERE m.rated_known) AS known,
                       count(*) FILTER (WHERE NOT m.rated_known) AS seen,
                       count(*) FILTER (WHERE m.vocab_id IS NULL) AS none,
                       count(*) FILTER (WHERE m.vocab_id IS NULL AND o.vocab_id IS NOT NULL) AS other
                  FROM it
                  LEFT JOIN m ON m.vocab_id = it.vocab_id
                  LEFT JOIN o ON o.vocab_id = it.vocab_id
                 GROUP BY it.level_idx) x
    );
END
$$;

CREATE OR REPLACE FUNCTION public.knowledge_report_activity(
    p_user_id uuid,
    p_language_id smallint,
    p_days integer DEFAULT 91,
    p_as_of timestamptz DEFAULT now())
RETURNS jsonb
LANGUAGE sql
STABLE
SECURITY INVOKER
SET search_path = public, pg_temp
AS $$
WITH o AS (
    SELECT ea.created_at AS at, ea.is_correct
      FROM exercise_attempts ea
      JOIN dim_word_senses s ON s.id = ea.sense_id
     WHERE ea.user_id = p_user_id AND ea.is_first_attempt AND s.word_language_id = p_language_id
       AND ea.created_at > p_as_of - make_interval(days => p_days) AND ea.created_at <= p_as_of
    UNION ALL
    SELECT w.created_at, w.is_correct
      FROM word_quiz_results w
      JOIN dim_word_senses s ON s.id = w.sense_id
     WHERE w.user_id = p_user_id AND s.word_language_id = p_language_id
       AND w.created_at > p_as_of - make_interval(days => p_days) AND w.created_at <= p_as_of
), h AS (
    SELECT date_trunc('hour', o.at, 'UTC') AS hour,
           count(*) AS checks,
           count(*) FILTER (WHERE NOT o.is_correct) AS wrong
      FROM o
     GROUP BY 1
)
SELECT jsonb_build_object('hours', coalesce(jsonb_agg(jsonb_build_array(
           to_char(h.hour AT TIME ZONE 'UTC', 'YYYY-MM-DD"T"HH24":00:00Z"'), h.checks, h.wrong)
           ORDER BY h.hour), '[]'::jsonb))
  FROM h;
$$;

REVOKE ALL ON FUNCTION public.knowledge_list_buckets(uuid, smallint, integer[], smallint[])
  FROM PUBLIC, anon, authenticated;
GRANT EXECUTE ON FUNCTION public.knowledge_list_buckets(uuid, smallint, integer[], smallint[])
  TO service_role;
REVOKE ALL ON FUNCTION public.knowledge_report_activity(uuid, smallint, integer, timestamptz)
  FROM PUBLIC, anon, authenticated;
GRANT EXECUTE ON FUNCTION public.knowledge_report_activity(uuid, smallint, integer, timestamptz)
  TO service_role;

COMMIT;
