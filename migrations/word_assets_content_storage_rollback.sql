-- =============================================================================
-- word_assets_content_storage_rollback.sql — undo ADR-083 Phase 1.
-- STATUS: NOT APPLIED.
--
-- Precondition: every row has its content inline again. Run first:
--   PYTHONPATH=. python scripts/backfill_word_asset_content.py --restore --apply
-- and revert the code that selects content_path and writes to Storage (there is no mode switch).
--
-- VERIFY BEFORE (must be 0, or SET NOT NULL fails):
--   SELECT count(*) FROM public.word_assets WHERE content IS NULL;
--
-- The bucket and its files are kept (delete them in the dashboard once rolled back).
-- The view goes back to counting sentences from content.
-- =============================================================================

BEGIN;

CREATE OR REPLACE VIEW public.v_ladder_judge_reject_rates
WITH (security_invoker = true)   -- as live (security_views_invoker.sql)
AS
 WITH exercise_judges AS (
         SELECT e.language_id, e.ladder_level, wa.prompt_version, j.judge_key,
            COALESCE((NULLIF(((e.tags -> j.judge_key) ->> 'rejected'::text), ''::text))::integer, 0) AS rejected,
            COALESCE((NULLIF(((e.tags -> j.judge_key) ->> 'kept'::text), ''::text))::integer, 0) AS kept
           FROM ((exercises e
             JOIN word_assets wa ON ((wa.id = e.word_asset_id)))
             CROSS JOIN LATERAL ( VALUES ('cloze_judge'::text), ('l1_distractor_judge'::text),
                                         ('collocation_judge'::text), ('sentence_validity_judge'::text)) j(judge_key))
          WHERE (e.tags ? j.judge_key)
        ), exercise_agg AS (
         SELECT exercise_judges.language_id, exercise_judges.ladder_level, exercise_judges.prompt_version,
            exercise_judges.judge_key, count(*) AS exercises_n, sum(exercise_judges.rejected) AS rejected_n,
            sum(exercise_judges.kept) AS kept_n, sum((exercise_judges.rejected + exercise_judges.kept)) AS items_n
           FROM exercise_judges
          GROUP BY exercise_judges.language_id, exercise_judges.ladder_level, exercise_judges.prompt_version,
                   exercise_judges.judge_key
        ), p1_assets AS (
         SELECT wa.language_id, wa.prompt_version,
            COALESCE(jsonb_array_length((wa.content -> 'sentences'::text)), 0) AS sent_n,
            ( SELECT count(*) AS count FROM unnest(wa.validation_warnings) w(w)
                  WHERE (w.w ~~ 'P1 sentence[%] rejected%'::text)) AS rejected_sent_n
           FROM word_assets wa
          WHERE ((wa.asset_type = 'prompt1_core'::text) AND (wa.validation_warnings IS NOT NULL)
                 AND (EXISTS ( SELECT 1 FROM unnest(wa.validation_warnings) w(w) WHERE (w.w ~~ 'P1 sentence[%'::text))))
        ), p1_agg AS (
         SELECT p1_assets.language_id, NULL::integer AS ladder_level, p1_assets.prompt_version,
            'p1_sentence_judge'::text AS judge_key, count(*) AS exercises_n,
            sum(p1_assets.rejected_sent_n) AS rejected_n,
            sum((p1_assets.sent_n - p1_assets.rejected_sent_n)) AS kept_n, sum(p1_assets.sent_n) AS items_n
           FROM p1_assets
          GROUP BY p1_assets.language_id, p1_assets.prompt_version
        )
 SELECT exercise_agg.language_id, exercise_agg.ladder_level, exercise_agg.prompt_version, exercise_agg.judge_key,
    exercise_agg.exercises_n, exercise_agg.rejected_n, exercise_agg.kept_n, exercise_agg.items_n,
    round(((exercise_agg.rejected_n)::numeric / (NULLIF(exercise_agg.items_n, 0))::numeric), 4) AS reject_rate
   FROM exercise_agg
UNION ALL
 SELECT p1_agg.language_id, p1_agg.ladder_level, p1_agg.prompt_version, p1_agg.judge_key, p1_agg.exercises_n,
    p1_agg.rejected_n, p1_agg.kept_n, p1_agg.items_n,
    round((p1_agg.rejected_n / (NULLIF(p1_agg.items_n, 0))::numeric), 4) AS reject_rate
   FROM p1_agg;

DROP FUNCTION IF EXISTS public.word_assets_restore_content(integer, jsonb);
DROP FUNCTION IF EXISTS public.word_assets_move_content(integer, text, jsonb);

ALTER TABLE public.word_assets DROP CONSTRAINT IF EXISTS word_assets_content_present;
ALTER TABLE public.word_assets ALTER COLUMN content SET NOT NULL;
ALTER TABLE public.word_assets DROP COLUMN IF EXISTS sentence_n;
ALTER TABLE public.word_assets DROP COLUMN IF EXISTS content_path;

NOTIFY pgrst, 'reload schema';

COMMIT;
