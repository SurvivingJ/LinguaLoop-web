-- Rollback for dt_repair_drill_event.sql (answer lock-in drill).
-- Restores the original eight-value kind CHECK of dt_guided_self_repair.sql.
--
-- Rows with kind = 'drill_finished' would violate the restored constraint, so
-- they are deleted FIRST. That discards the drill log (one row per drill);
-- nothing else reads it, and outcome / queue / schedule are not derived from it.
-- Written, NOT applied.

BEGIN;

DELETE FROM public.dt_repair_event
 WHERE kind = 'drill_finished';

ALTER TABLE public.dt_repair_event
    DROP CONSTRAINT IF EXISTS dt_repair_event_kind_check;

ALTER TABLE public.dt_repair_event
    ADD CONSTRAINT dt_repair_event_kind_check
    CHECK (kind IN ('step_opened','hint_shown','revision_checked','answer_shown',
                    'disputed','kept','skipped','episode_closed'))
    NOT VALID;

COMMIT;

ALTER TABLE public.dt_repair_event
    VALIDATE CONSTRAINT dt_repair_event_kind_check;
