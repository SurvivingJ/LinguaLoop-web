-- =============================================================================
-- word_assets_content_storage.sql — ADR-080 Phase 1: word_assets.content can live in
-- Supabase Storage (one file per sense), with the private bucket and the move RPC.
-- Date: 2026-12-12   Task: TASK-1217 (code review 2026-12-11, item 8)
-- Spec: wiki/decisions/ADR-080-word-asset-content-in-storage.md
--
-- STATUS: APPLIED to the live project 2026-12-13 (owner's go-ahead), VALIDATE CONSTRAINT run after.
--   Checked after: content nullable, 0 rows with content_path, constraint validated, bucket private/1 MB,
--   view runs (14 rows), both functions service_role-only. The backfill has NOT been run.
--
-- Additive and catalog-only: no existing row is rewritten (the database is ~439 MB of the
-- 500 MB cap; an UPDATE of all 96,930 rows would write ~112 MB of new row versions).
--   * content_path text NULL       the sense's file, {lang}/{sense_id}.{sha256[:16]}.json
--   * sentence_n smallint NULL     prompt1_core sentence count, kept for the reject-rate view
--                                  once content leaves the row (set by the move RPC)
--   * content DROP NOT NULL, plus CHECK (content IS NOT NULL OR content_path IS NOT NULL)
--   * word_assets_move_content(...)   per-sense move, guarded by jsonb equality
--   * v_ladder_judge_reject_rates      reads sentence_n when content is NULL
--   * private bucket word-asset-content (1 MB per file, application/json)
--
-- Nothing changes behaviour until WORD_ASSET_CONTENT_MODE is set to read (after this
-- migration) and the backfill (scripts/backfill_word_asset_content.py) is run.
--
-- VERIFY BEFORE (expect: content_path absent; 96,930-ish rows; bucket absent):
--   SELECT column_name FROM information_schema.columns
--    WHERE table_schema='public' AND table_name='word_assets' AND column_name IN ('content_path','sentence_n');
--   SELECT count(*) FROM public.word_assets;
--   SELECT id FROM storage.buckets WHERE id = 'word-asset-content';
--
-- VERIFY AFTER:
--   SELECT is_nullable FROM information_schema.columns
--    WHERE table_schema='public' AND table_name='word_assets' AND column_name='content';   -- YES
--   SELECT count(*) FROM public.word_assets WHERE content_path IS NOT NULL;                -- 0
--   SELECT * FROM public.v_ladder_judge_reject_rates LIMIT 1;                               -- runs
--   SELECT public, file_size_limit FROM storage.buckets WHERE id = 'word-asset-content';   -- f, 1048576
--
-- Rollback: migrations/word_assets_content_storage_rollback.sql, only while no row has
-- content IS NULL (run the backfill script with --restore first).
-- =============================================================================

BEGIN;

ALTER TABLE public.word_assets
    ADD COLUMN IF NOT EXISTS content_path text,
    ADD COLUMN IF NOT EXISTS sentence_n smallint;

ALTER TABLE public.word_assets ALTER COLUMN content DROP NOT NULL;

-- NOT VALID: recorded under a brief lock, no scan; validated after COMMIT (below).
ALTER TABLE public.word_assets
    ADD CONSTRAINT word_assets_content_present
    CHECK (content IS NOT NULL OR content_path IS NOT NULL) NOT VALID;

COMMENT ON COLUMN public.word_assets.content_path IS
    'ADR-080: Storage file (bucket word-asset-content) holding {asset_type: content} for the '
    'whole sense. Inline content, when present, wins.';
COMMENT ON COLUMN public.word_assets.sentence_n IS
    'ADR-080: prompt1_core sentence count, for v_ladder_judge_reject_rates once content is NULL.';

-- -----------------------------------------------------------------------------
-- Per-sense move. p_expected is {asset_type: content} as the caller read it and wrote to
-- p_path. A row is moved only while its inline content still equals what was written, so a
-- regeneration between the read and the move is never lost (that row stays inline).
-- One UPDATE sets content_path, clears content and fills sentence_n: one new row version.
-- -----------------------------------------------------------------------------
CREATE OR REPLACE FUNCTION public.word_assets_move_content(
    p_sense_id integer, p_path text, p_expected jsonb)
RETURNS integer
LANGUAGE sql
SECURITY INVOKER
SET search_path = public, pg_temp
AS $$
    WITH moved AS (
        UPDATE public.word_assets wa
           SET content_path = p_path,
               sentence_n = CASE WHEN wa.asset_type = 'prompt1_core'
                                 THEN COALESCE(jsonb_array_length(wa.content -> 'sentences'), 0)
                                 ELSE wa.sentence_n END,
               content = NULL
         WHERE wa.sense_id = p_sense_id
           AND wa.content IS NOT NULL
           AND p_expected ? wa.asset_type
           AND wa.content = p_expected -> wa.asset_type
        RETURNING 1
    )
    SELECT count(*)::integer FROM moved;
$$;

REVOKE ALL ON FUNCTION public.word_assets_move_content(integer, text, jsonb) FROM PUBLIC, anon, authenticated;
GRANT EXECUTE ON FUNCTION public.word_assets_move_content(integer, text, jsonb) TO service_role;

-- Inverse, for --restore: put the file's content back inline (content_path kept, harmless).
CREATE OR REPLACE FUNCTION public.word_assets_restore_content(p_sense_id integer, p_bundle jsonb)
RETURNS integer
LANGUAGE sql
SECURITY INVOKER
SET search_path = public, pg_temp
AS $$
    WITH restored AS (
        UPDATE public.word_assets wa
           SET content = p_bundle -> wa.asset_type
         WHERE wa.sense_id = p_sense_id
           AND wa.content IS NULL
           AND p_bundle ? wa.asset_type
        RETURNING 1
    )
    SELECT count(*)::integer FROM restored;
$$;

REVOKE ALL ON FUNCTION public.word_assets_restore_content(integer, jsonb) FROM PUBLIC, anon, authenticated;
GRANT EXECUTE ON FUNCTION public.word_assets_restore_content(integer, jsonb) TO service_role;

-- -----------------------------------------------------------------------------
-- The reject-rate view counted P1 sentences from content; keep it working once content is NULL.
-- Identical to the live definition (2026-12-12) except sent_n.
-- -----------------------------------------------------------------------------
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
            COALESCE(wa.sentence_n::integer, jsonb_array_length((wa.content -> 'sentences'::text)), 0) AS sent_n,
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

-- -----------------------------------------------------------------------------
-- Private bucket (service key only; no signed URLs)
-- -----------------------------------------------------------------------------
INSERT INTO storage.buckets (id, name, public, file_size_limit, allowed_mime_types)
VALUES ('word-asset-content', 'word-asset-content', false, 1048576, ARRAY['application/json'])
ON CONFLICT (id) DO NOTHING;

NOTIFY pgrst, 'reload schema';

COMMIT;

-- Scans existing rows under SHARE UPDATE EXCLUSIVE (reads and writes continue).
ALTER TABLE public.word_assets VALIDATE CONSTRAINT word_assets_content_present;
