-- =============================================================================
-- calibration_level_evidence_backfill.sql — the words already answered in a level test
-- =============================================================================
-- Gives them what calibration_level_evidence.sql writes from now on (ADR-095):
--   right, but p under 0.75           -> p 0.75 and its status; nothing else changes
--   half right, with no knowledge row -> a "seen" row dated when it was answered
-- Taken from each word's latest finished level-test answer. Left alone: words marked
-- unknown by the learner, words with as many wrong direct checks as right ones, words
-- with any evidence later than the level test, and every wrong answer.
--
-- What it changed is kept in backup.level_evidence_20261230 for
-- calibration_level_evidence_backfill_rollback.sql.
-- Dry run: calibration_level_evidence_backfill_dry_run.sql (read only, same selection).
-- Idempotent: a second run finds nothing to change. Row locks only.
-- REQUIRES USER APPROVAL TO APPLY LIVE.
-- =============================================================================

BEGIN;

CREATE SCHEMA IF NOT EXISTS backup;
CREATE TABLE IF NOT EXISTS backup.level_evidence_20261230 (
    user_id uuid NOT NULL, sense_id integer NOT NULL,
    action text NOT NULL CHECK (action IN ('raised', 'added')),
    old_p_known numeric(5,4), old_status text, old_updated_at timestamptz,
    applied_at timestamptz NOT NULL DEFAULT now(),
    PRIMARY KEY (user_id, sense_id));
ALTER TABLE backup.level_evidence_20261230 ENABLE ROW LEVEL SECURITY;
REVOKE ALL ON backup.level_evidence_20261230 FROM PUBLIC, anon, authenticated;

CREATE TEMP TABLE level_plan ON COMMIT DROP AS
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
;

INSERT INTO backup.level_evidence_20261230 (user_id, sense_id, action, old_p_known, old_status, old_updated_at)
SELECT user_id, sense_id, action, old_p_known, old_status, old_updated_at
  FROM level_plan WHERE action <> 'unchanged'
ON CONFLICT (user_id, sense_id) DO NOTHING;

UPDATE user_vocabulary_knowledge k
   SET p_known = l.new_p, status = bkt_status(l.new_p), updated_at = now()
  FROM level_plan l
 WHERE l.action = 'raised' AND k.user_id = l.user_id AND k.sense_id = l.sense_id;

INSERT INTO user_vocabulary_knowledge
    (user_id, sense_id, language_id, p_known, status, evidence_count, last_evidence_at, created_at, updated_at)
SELECT user_id, sense_id, language_id, new_p, bkt_status(new_p), 0, done_at, done_at, now()
  FROM level_plan WHERE action = 'added'
ON CONFLICT (user_id, sense_id) DO NOTHING;

COMMIT;
