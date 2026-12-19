-- Drop two unused indexes (code review 2026-12-11, item 8). APPLIED 2026-12-13, one statement per call;
-- no invalid indexes left. VACUUM FULL public.llm_calls was run the same day (3816 kB -> 136 kB).
--
-- Checked 2026-12-12 in pg_stat_user_indexes (stats never reset):
--   idx_dim_character_components_components  GIN(components)   2416 kB  idx_scan 1 (last 2026-08-11)
--   idx_word_assets_batch                    btree(generation_batch_id) partial  1024 kB  idx_scan 0
-- No application query filters on dim_character_components.components (the
-- lexicon loads the whole table, PR #65) or on word_assets.generation_batch_id,
-- and no foreign key references word_assets.generation_batch_id.
--
-- DROP INDEX CONCURRENTLY cannot run inside a transaction block: run each
-- statement on its own (SQL editor, one at a time), not through apply_migration.

DROP INDEX CONCURRENTLY IF EXISTS public.idx_dim_character_components_components;
DROP INDEX CONCURRENTLY IF EXISTS public.idx_word_assets_batch;

-- Rollback:
--   CREATE INDEX CONCURRENTLY idx_dim_character_components_components
--     ON public.dim_character_components USING gin (components);
--   CREATE INDEX CONCURRENTLY idx_word_assets_batch
--     ON public.word_assets USING btree (generation_batch_id)
--     WHERE (generation_batch_id IS NOT NULL);
