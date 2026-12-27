-- Rollback for migrations/dt_repair_prompt_blind_items.sql. The forward file was applied 2026-12-27; this one was not run.
-- Puts error 27 back as it was stored on 2026-12-26, points item 10 at it again and makes
-- items 44 and 46 due (they are dropped again by their own expires_at).

BEGIN;

INSERT INTO public.dt_error_instance (
    id, submission_id, span_reproduction, span_reference, category, subtype, source,
    severity, learner_form, corrected_form, explanation, confidence, is_mistake,
    created_at, taxonomy_version, explanation_variant, remap_flag, sentence_index,
    model_severity, model_note, span_source, correction_source, confidence_label,
    explanation_source)
OVERRIDING SYSTEM VALUE VALUES (
    27,
    56,
    '[9, 12]',
    '[9, 14]',
    'lexical',
    'omission',
    'intralingual',
    'minor',
    '牙医说',
    '牙医叔叔说',
    'Something required is missing here: the reference has “牙医叔叔说”, and part or all of it is missing from your sentence.',
    0.6,
    false,
    '2026-11-16T21:33:19.120823+00:00',
    6,
    NULL,
    NULL,
    1,
    'minor',
    'The reference uses the affectionate address "牙医叔叔"; dropping it loses the childlike tone of the original.',
    'exact',
    'model_quote',
    'medium',
    'model')
ON CONFLICT (id) DO NOTHING;

UPDATE public.dt_repair_item
   SET error_id = 27, subtype = 'omission', severity = 'minor', confidence = 0.6,
       ladder = 'short', step_kind = 'repair', span_start = 0, span_end = 3,
       active = '{"end": 3, "form": "牙医说", "start": 0, "subtype": "omission", "error_id": 27, "severity": "minor", "span_source": "exact", "corrected_form": "牙医叔叔说", "correction_source": "model_quote"}'::jsonb
 WHERE id = 10 AND error_id = 28 AND NOT sitting_open;

UPDATE public.dt_repair_item
   SET queue_status = 'due'
 WHERE id IN (44, 46) AND submission_id = 137 AND queue_status = 'retired';

COMMIT;
