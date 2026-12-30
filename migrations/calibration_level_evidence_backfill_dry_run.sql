-- =============================================================================
-- calibration_level_evidence_backfill_dry_run.sql — what the backfill would change
-- =============================================================================
-- READ ONLY. The selection between the markers is the backfill's own
-- (tests/test_calibration_level_sql.py checks that the two files agree).
-- One row per learner, outcome and action, with the number of words.
-- =============================================================================
WITH level_plan AS (
--<selection>
WITH roots AS (
    SELECT DISTINCT ON (r.user_id, s.word_language_id, r.anchor_vocab_id)
           r.user_id, s.word_language_id AS language_id, r.anchor_sense_id AS sense_id, r.anchor_vocab_id AS vocab_id,
           r.item_kind, r.is_correct, q.is_correct AS read_ok,
           coalesce(q.answered_at, r.answered_at) AS done_at, v.frequency_rank AS zipf
      FROM calibration_responses r
      JOIN calibration_sessions s ON s.id = r.session_id AND s.mode = 'level'
      JOIN dim_vocabulary v ON v.id = r.anchor_vocab_id
      LEFT JOIN LATERAL (
           SELECT x.is_correct, x.answered_at FROM calibration_responses x
            WHERE x.pair_response_id = r.id AND x.item_kind = 'reading' AND x.answered_at IS NOT NULL
            ORDER BY x.id DESC LIMIT 1) q ON true
     WHERE r.answered_at IS NOT NULL AND r.pair_response_id IS NULL
       AND (r.item_kind = 'reading' OR q.is_correct IS NOT NULL
            OR calibration_placement_reading_exempt(v.lemma, s.word_language_id)
            OR s.result -> 'r' @> to_jsonb(r.anchor_vocab_id))
     ORDER BY r.user_id, s.word_language_id, r.anchor_vocab_id, r.id DESC
), o AS (
    SELECT roots.*,
           CASE WHEN item_kind = 'reading' THEN CASE WHEN is_correct THEN 'partial' ELSE 'none' END
                WHEN NOT is_correct THEN 'wrong'
                WHEN read_ok IS FALSE THEN 'partial'
                ELSE 'right' END AS kind
      FROM roots
)
SELECT o.user_id, o.sense_id, o.language_id, o.kind, o.done_at,
       CASE WHEN o.kind = 'right' AND k.p_known < 0.75 AND k.status <> 'user_marked_unknown'
                 AND coalesce(k.word_test_correct, 0) > coalesce(k.word_test_wrong, 0)
                 AND k.last_evidence_at <= o.done_at THEN 'raised'
            WHEN o.kind = 'partial' AND NOT EXISTS (
                 SELECT 1 FROM user_vocabulary_knowledge k2
                   JOIN dim_word_senses d ON d.id = k2.sense_id AND d.sense_rank = 1
                  WHERE k2.user_id = o.user_id AND d.vocab_id = o.vocab_id) THEN 'added'
            ELSE 'unchanged' END AS action,
       k.p_known AS old_p_known, k.status AS old_status, k.updated_at AS old_updated_at,
       CASE WHEN o.kind = 'right' THEN 0.75
            ELSE CASE WHEN o.zipf >= 5.0 THEN 0.45 WHEN o.zipf >= 4.0 THEN 0.35 ELSE 0.20 END END AS new_p
  FROM o
  LEFT JOIN user_vocabulary_knowledge k ON k.user_id = o.user_id AND k.sense_id = o.sense_id
--</selection>
)
SELECT left(user_id::text, 8) AS learner, language_id, kind, action, count(*) AS words,
       min(old_p_known) AS old_min, max(old_p_known) AS old_max, min(new_p) AS new_min, max(new_p) AS new_max
  FROM level_plan
 GROUP BY 1, 2, 3, 4
 ORDER BY 1, 2, 3, 4;
