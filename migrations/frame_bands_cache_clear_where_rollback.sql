-- Rollback of frame_bands_cache_clear_where.sql: the function as it was.

CREATE OR REPLACE FUNCTION public.knowledge_frame_bands_cache_clear()
 RETURNS trigger
 LANGUAGE plpgsql
 SECURITY DEFINER
 SET search_path TO 'public', 'pg_temp'
AS $function$
BEGIN
    DELETE FROM public.knowledge_frame_bands_cache;
    RETURN NULL;
END;
$function$;
REVOKE ALL ON FUNCTION public.knowledge_frame_bands_cache_clear() FROM PUBLIC, anon, authenticated;
