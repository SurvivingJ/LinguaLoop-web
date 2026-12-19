-- Rollback of shadowing_sentence_audio.sql (TASK-1329, ADR-080).
-- Drops the per-sentence clip table. The app keeps working: the shadowing API
-- treats a missing table as "no clips". The mp3 files under shadow/ in R2 are
-- not deleted by this.
BEGIN;
DROP TABLE IF EXISTS public.test_sentence_audio;
COMMIT;
