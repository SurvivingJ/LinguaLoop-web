-- =============================================================================
-- calibration_level_evidence_backfill_rollback.sql — undoes calibration_level_evidence_backfill.sql
-- =============================================================================
-- Puts back the rating of each raised word and removes each added "seen" row, except where
-- the word has had new evidence since: that row is the learner's later work and stays.
-- The record in backup.level_evidence_20261230 is kept; drop the table by hand when done.
-- REQUIRES USER APPROVAL TO APPLY LIVE.
-- =============================================================================

BEGIN;

UPDATE user_vocabulary_knowledge k
   SET p_known = b.old_p_known, status = b.old_status, updated_at = b.old_updated_at
  FROM backup.level_evidence_20261230 b
 WHERE b.action = 'raised' AND k.user_id = b.user_id AND k.sense_id = b.sense_id
   AND k.p_known = 0.75 AND k.updated_at = b.applied_at;

DELETE FROM user_vocabulary_knowledge k
 USING backup.level_evidence_20261230 b
 WHERE b.action = 'added' AND k.user_id = b.user_id AND k.sense_id = b.sense_id
   AND k.updated_at = b.applied_at;

COMMIT;
