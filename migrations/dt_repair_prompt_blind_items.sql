-- Repairs three queued repair items and one stored error (ADR-091). Data only; run once.
--
-- 1. Error 27 (submission 56) marks 牙医说 as an omission of 牙医叔叔说. The learner translated
--    from "The dentist said ...", which never mentions 叔叔, so it is not a mistake. Item 10
--    now practises the sentence's other error (28, word choice), and error 27 is deleted.
-- 2. Items 44 and 46 (submission 137) belong to a passage that was rewritten after grading. It now has
--    two sentences instead of four and the learner's sentences no longer match one of them,
--    so they cannot be practised as single sentences: retired.
--
-- Rows: dt_repair_item 3 updated, dt_error_instance 1 deleted. dt_grade is not touched: the
-- band of submission 56 stays as the learner saw it.
-- Each statement names the state it expects; running it again changes nothing.
-- Rollback: migrations/dt_repair_prompt_blind_items_rollback.sql

BEGIN;

UPDATE public.dt_repair_item AS i
   SET error_id = e.id,
       subtype = e.subtype,
       severity = e.severity,
       confidence = e.confidence,
       ladder = 'none',           -- hints.ladder_for('word_choice')
       step_kind = 'direct',      -- planner: a step with no ladder
       span_start = 3,
       span_end = 9,
       active = jsonb_build_object(
           'error_id', e.id, 'subtype', e.subtype, 'severity', e.severity, 'form', e.learner_form,
           'start', 3, 'end', 9, 'corrected_form', e.corrected_form,
           'correction_source', e.correction_source, 'span_source', e.span_source)
  FROM public.dt_error_instance AS e
 WHERE i.id = 10 AND i.error_id = 27 AND NOT i.sitting_open
   AND e.id = 28 AND e.submission_id = i.submission_id;

-- dt_repair_item.error_id cascades on delete, so this waits until no item points here.
DELETE FROM public.dt_error_instance AS e
 WHERE e.id = 27 AND e.submission_id = 56 AND e.corrected_form = '牙医叔叔说'
   AND NOT EXISTS (SELECT 1 FROM public.dt_repair_item AS i WHERE i.error_id = e.id);

UPDATE public.dt_repair_item
   SET queue_status = 'retired'
 WHERE id IN (44, 46) AND submission_id = 137 AND queue_status = 'due' AND NOT sitting_open;

COMMIT;
