-- Dual translation cross-worker grading claim.
--
-- POST /api/dual-translation/<id>/submit grades a submission with paid model
-- calls. Until now the only double-grading guard before the grade is stored
-- was a lock inside one app process, so a duplicate submit landing on
-- another worker paid the grader a second time (the stored grade still won:
-- dt_grade.submission_id is UNIQUE and dt_save_graded_submission serialises
-- the write — this is about not paying twice, not about correctness).
--
-- Two NULLable columns on dt_submission turn the submission row into a
-- lease: a submit atomically sets grading_claimed_at + grading_claim_token
-- only while the claim is empty or stale (older than the lease in
-- routes/dual_translation.py), grades, then clears its own claim. A submit
-- that loses the claim waits for the stored grade and serves it, exactly
-- like a same-process duplicate. A worker that dies mid-grade leaves a
-- claim that expires with the lease, so the submission is never stuck.
--
-- 1. Two NULLable columns; no default, so no table rewrite. Code deployed
--    before this change never reads or writes them.
-- 2. No backfill: every existing row is unclaimed, which is correct — a
--    graded submission is answered from dt_grade before any claim, and an
--    open one has nobody grading it.
--
-- Safe to apply before or after deploying the code that uses it: without
-- the columns the claim update fails, the app logs it once and falls back
-- to the in-process lock alone (Config.DT_GRADING_CLAIM), probing again
-- every 600 s — so applying this migration needs no restart.
-- Rollback: migrations/dt_grading_claim_rollback.sql

ALTER TABLE public.dt_submission
    ADD COLUMN IF NOT EXISTS grading_claimed_at timestamptz,
    ADD COLUMN IF NOT EXISTS grading_claim_token text;

COMMENT ON COLUMN public.dt_submission.grading_claimed_at IS
    'When a submit claimed this submission for grading (cross-worker lease, '
    'routes/dual_translation.py _try_claim). NULL = unclaimed. A claim older '
    'than the lease is stale and may be taken over, so a worker that dies '
    'mid-grade cannot stick the submission.';

COMMENT ON COLUMN public.dt_submission.grading_claim_token IS
    'Random token of the submit holding the grading claim; only the holder '
    'clears the claim (matched on this token), so a slow grader whose lease '
    'was taken over cannot clear the new holder''s claim.';
