-- Rollback of knowledge_report_work_mem.sql (TASK-1398)

ALTER FUNCTION public.knowledge_report_summary(uuid, smallint, timestamptz, integer, timestamptz[])
    RESET work_mem;

ALTER FUNCTION public.knowledge_report_words(uuid, smallint, smallint, jsonb, text, jsonb, integer, timestamptz)
    RESET work_mem;
