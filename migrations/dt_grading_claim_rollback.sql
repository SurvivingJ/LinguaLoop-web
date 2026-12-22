-- Rollback for migrations/dt_grading_claim.sql. Not applied; kept for an operator.
--
-- Dropping the columns while code that claims is live is safe but degrades
-- it: claim updates fail, the app logs once and falls back to the
-- in-process lock alone (Config.DT_GRADING_CLAIM), probing every 600 s.
-- Prefer reverting the code or exporting DT_GRADING_CLAIM=false first.

ALTER TABLE public.dt_submission
    DROP COLUMN IF EXISTS grading_claimed_at,
    DROP COLUMN IF EXISTS grading_claim_token;
