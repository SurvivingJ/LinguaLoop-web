-- =============================================================================
-- knowledge_level_census_rollback.sql  (TASK-1401) — reverses knowledge_level_census.sql.
-- Roll back the app code that calls it first. REQUIRES USER APPROVAL TO APPLY LIVE.
-- =============================================================================
DROP FUNCTION IF EXISTS public.knowledge_level_census(uuid, smallint, smallint, text, timestamptz, integer);
