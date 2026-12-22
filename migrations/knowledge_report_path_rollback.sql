-- =============================================================================
-- knowledge_report_path_rollback.sql — reverses knowledge_report_path.sql.
-- Without these functions "My vocabulary" shows no exam lists and no activity.
-- REQUIRES USER APPROVAL TO APPLY LIVE.
-- =============================================================================
DROP FUNCTION IF EXISTS public.knowledge_list_buckets(uuid, smallint, integer[], smallint[]);
DROP FUNCTION IF EXISTS public.knowledge_report_activity(uuid, smallint, integer, timestamptz);
