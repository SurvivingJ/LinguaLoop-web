-- frame_bands_cache_clear_where.sql - the quarantine list can be written through the API (TASK-1377)
-- Date: 2026-12-23. STATUS: NOT YET APPLIED.
--
-- calibration_anchor_blocklist and calibration_anchor_pool empty this cache on every
-- change. Supabase refuses a DELETE without WHERE for API callers, so the whole write
-- failed. WHERE true says the full clear is meant. CREATE OR REPLACE keeps the grants.
-- Rollback: frame_bands_cache_clear_where_rollback.sql

CREATE OR REPLACE FUNCTION public.knowledge_frame_bands_cache_clear()
 RETURNS trigger
 LANGUAGE plpgsql
 SECURITY DEFINER
 SET search_path TO 'public', 'pg_temp'
AS $function$
BEGIN
    DELETE FROM public.knowledge_frame_bands_cache WHERE true;
    RETURN NULL;
END;
$function$;
REVOKE ALL ON FUNCTION public.knowledge_frame_bands_cache_clear() FROM PUBLIC, anon, authenticated;
