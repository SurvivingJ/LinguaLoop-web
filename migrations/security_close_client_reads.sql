-- =============================================================================
-- security_close_client_reads.sql  (ADR-034 amendment 2026-12-22, database audit I1)
-- =============================================================================
-- Purpose: close every direct read of the public schema to the browser roles.
--   Before: anon could SELECT 25 tables and authenticated 43 tables + 1 view, so
--   anyone could download the whole dictionary (dim_vocabulary, dim_word_senses with
--   embeddings and validation notes) without signing in.
--   After: anon, authenticated and PUBLIC hold no privilege on any table or view in
--   public. service_role is untouched.
--
-- Pre-flight (2026-12-22): no browser code uses a Supabase client; in 24 h of API logs
-- all 44,782 REST requests used the service_role key. The app requires the service-role
-- key to start. Default privileges for tables created by postgres already exclude the
-- browser roles, so new tables start closed.
--
-- Row-level security and every policy are kept: security_close_client_reads_rollback.sql
-- restores the previous grants, and a future client (mobile app) can be given only the
-- tables it needs with GRANT SELECT.
--
-- Not covered: Supabase Auth, Storage buckets, and is_admin() / is_moderator(), which
-- answer only about the caller and are used by the kept policies.
--
-- Catalog-only, idempotent, touches no row.
-- =============================================================================

BEGIN;

SET LOCAL lock_timeout = '5s';

REVOKE ALL ON ALL TABLES IN SCHEMA public FROM PUBLIC, anon, authenticated;

DO $$
DECLARE v_open text; v_lost text;
BEGIN
  SELECT string_agg(DISTINCT c.relname, ', ') INTO v_open
  FROM pg_class c
  CROSS JOIN (VALUES ('anon'), ('authenticated')) r(rolname)
  WHERE c.relnamespace = 'public'::regnamespace
    AND c.relkind IN ('r', 'p', 'v', 'm', 'f')
    AND (has_table_privilege(r.rolname, c.oid,
           'SELECT,INSERT,UPDATE,DELETE,TRUNCATE,REFERENCES,TRIGGER')
         OR has_any_column_privilege(r.rolname, c.oid, 'SELECT,INSERT,UPDATE,REFERENCES'));
  IF v_open IS NOT NULL THEN
    RAISE EXCEPTION 'still open to browser roles: %', v_open;
  END IF;

  SELECT string_agg(c.relname, ', ') INTO v_lost
  FROM pg_class c
  WHERE c.relnamespace = 'public'::regnamespace
    AND c.relkind IN ('r', 'p', 'v', 'm', 'f')
    AND NOT has_table_privilege('service_role', c.oid, 'SELECT');
  IF v_lost IS NOT NULL THEN
    RAISE EXCEPTION 'service_role cannot read: %', v_lost;
  END IF;
END $$;

COMMIT;
