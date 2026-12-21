-- =============================================================================
-- db_review_exercise_tags_trim.sql — database design review (Dec 2026), fix 4.
-- Date: 2026-12-21
--
-- exercises.tags repeated three things held elsewhere on every one of ~184k rows:
--   ladder_level   (equal to the ladder_level column on every row)
--   semantic_class (a copy of dim_vocabulary.semantic_class; 6,182 rows had drifted)
--   provenance     (one value per word; the per-sentence sources stay on the word
--                   asset, reached through word_asset_id)
-- Removing them takes tags from 42.9 MB to 18.8 MB (measured 2026-12-21). Nothing reads
-- these keys: the app reads tags.variant and the eval script reads *_judge keys.
--
-- One statement rewrites the table compactly (no dead rows to vacuum away), but it needs
-- room for the new copy while the old one exists: about 70 MB at the peak. Run it only
-- with that much headroom under the 500 MB limit, at a quiet time (it locks exercises
-- for the rewrite, estimated under a minute).
-- STATUS: not applied yet (2026-12-21).
-- Rollback: db_review_exercise_tags_trim_rollback.sql puts ladder_level and
-- semantic_class back from their sources (provenance can be recomputed from the assets).
-- =============================================================================

ALTER TABLE public.exercises
    ALTER COLUMN tags TYPE jsonb
    USING (tags - 'ladder_level' - 'semantic_class' - 'provenance');
