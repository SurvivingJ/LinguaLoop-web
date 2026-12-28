-- knowledge_report_work_mem.sql (TASK-1398)
-- Date: 2026-12-27
--
-- At 26,000 tracked senses the two report functions wrote about 4 MB of temporary
-- files under the default work_mem (2,184 kB); 8 MB writes none. See
-- wiki/evaluations/knowledge-report-perf-2026-12-27.md. The two CREATE files
-- carry the same SET clause, so running them again keeps it.
--
-- Rollback: knowledge_report_work_mem_rollback.sql
-- =============================================================================

ALTER FUNCTION public.knowledge_report_summary(uuid, smallint, timestamptz, integer, timestamptz[])
    SET work_mem = '8MB';

ALTER FUNCTION public.knowledge_report_words(uuid, smallint, smallint, jsonb, text, jsonb, integer, timestamptz)
    SET work_mem = '8MB';
