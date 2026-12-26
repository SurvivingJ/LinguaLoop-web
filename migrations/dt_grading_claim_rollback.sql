-- Rollback for migrations/dt_grading_claim.sql. Not applied; kept for an operator.
--
-- Revert the code that claims before dropping the columns: with them gone
-- every submit still grades, but logs a claim warning and loses the
-- cross-worker protection.

ALTER TABLE public.dt_submission
    DROP COLUMN IF EXISTS grading_claimed_at,
    DROP COLUMN IF EXISTS grading_claim_token;
