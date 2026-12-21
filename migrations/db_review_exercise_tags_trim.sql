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
-- STATUS: APPLIED 2026-12-21, NOT with the ALTER below. There wasn't room for a full
-- table rewrite, so it ran as batched UPDATEs (20-40k rows each) of
--     SET tags = tags - 'ladder_level' - 'semantic_class' - 'provenance'
-- with VACUUM after each batch, then REINDEX CONCURRENTLY of the eight exercises
-- indexes. Result: tags 42.9 MB -> 18.6 MB; the freed ~24 MB stays inside the
-- exercises heap for new rows until a later VACUUM FULL. Database 451.6 MB -> 453.6 MB
-- (the backup tables below are 2.4 MB).
-- Backup (checked: rebuilding tags from it matched all 183,909 rows before the trim):
--   backup.exercise_tags_trim_20261221       one row per sense: semantic_class, provenance
--   backup.exercise_tags_trim_20261221_rows  rows that lacked one or more of the keys
-- Rollback: db_review_exercise_tags_trim_rollback.sql rebuilds the exact old tags from
-- the backup tables.
-- =============================================================================

ALTER TABLE public.exercises
    ALTER COLUMN tags TYPE jsonb
    USING (tags - 'ladder_level' - 'semantic_class' - 'provenance');
