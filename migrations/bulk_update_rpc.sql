-- =============================================================================
-- bulk_update_rpc.sql  (database audit 2026-12-22, S6)
-- =============================================================================
-- Maintenance scripts that give many rows different values sent one request per row
-- or per value: 20,852 PATCHes to dim_word_senses in 90 minutes on 2026-12-22. The REST
-- API has no such bulk form (an upsert needs every NOT NULL column). This is the one
-- function behind scripts/_common.py bulk_update().
--
--   select public.bulk_update('dim_vocabulary', '[{"id": 1, "reading": "a"}, {"id": 2, "reading": "b"}]');
--
--   * p_rows: a JSON array; every row has "id" and the same other columns. Values are
--     cast to the column types (arrays, jsonb and halfvec included); null clears.
--   * Returns the number of rows changed. Rows whose values are already equal are not
--     rewritten; ids that do not exist are ignored.
--   * Refuses: a row without id, rows with different columns, a repeated id, an unknown
--     column, a table outside public. The whole call is one transaction.
--
-- SECURITY INVOKER and service_role only: it can do nothing the caller's own PATCH could not.
-- STATUS: NOT APPLIED. Only scripts call it; apply before running them, no app deploy involved.
-- Test: tests/sql/test_bulk_update.sql
-- Rollback: DROP FUNCTION public.bulk_update(text, jsonb);
-- =============================================================================

CREATE OR REPLACE FUNCTION public.bulk_update(p_table text, p_rows jsonb)
RETURNS integer
LANGUAGE plpgsql
SECURITY INVOKER
SET search_path = public, pg_temp
AS $$
DECLARE
    v_cols    text[];
    v_unknown text;
    v_changed integer;
BEGIN
    IF jsonb_typeof(p_rows) IS DISTINCT FROM 'array' THEN
        RAISE EXCEPTION 'bulk_update: p_rows must be a JSON array' USING ERRCODE = '22023';
    END IF;
    IF jsonb_array_length(p_rows) = 0 THEN
        RETURN 0;
    END IF;
    IF to_regclass(format('public.%I', p_table)) IS NULL THEN
        RAISE EXCEPTION 'bulk_update: no table public.%', p_table USING ERRCODE = '42P01';
    END IF;

    SELECT array_agg(k ORDER BY k) INTO v_cols
      FROM jsonb_object_keys(p_rows -> 0) k WHERE k <> 'id';
    IF v_cols IS NULL THEN
        RAISE EXCEPTION 'bulk_update: no column to update' USING ERRCODE = '22023';
    END IF;
    -- A column missing from one row would otherwise be written as NULL.
    IF EXISTS (SELECT 1 FROM jsonb_array_elements(p_rows) e
                WHERE (e ->> 'id') IS NULL
                   OR NOT e ?& v_cols
                   OR (SELECT count(*) FROM jsonb_object_keys(e)) <> cardinality(v_cols) + 1) THEN
        RAISE EXCEPTION 'bulk_update: every row needs an id and the same columns' USING ERRCODE = '22023';
    END IF;
    IF (SELECT count(*) <> count(DISTINCT e ->> 'id') FROM jsonb_array_elements(p_rows) e) THEN
        RAISE EXCEPTION 'bulk_update: the same id twice' USING ERRCODE = '22023';
    END IF;
    SELECT string_agg(c, ', ') INTO v_unknown
      FROM unnest(v_cols) c
     WHERE NOT EXISTS (SELECT 1 FROM pg_attribute a
                        WHERE a.attrelid = to_regclass(format('public.%I', p_table))
                          AND a.attname = c AND a.attnum > 0 AND NOT a.attisdropped);
    IF v_unknown IS NOT NULL THEN
        RAISE EXCEPTION 'bulk_update: no column % on %', v_unknown, p_table USING ERRCODE = '42703';
    END IF;

    EXECUTE format(
        'UPDATE public.%1$I t SET %2$s
           FROM jsonb_populate_recordset(NULL::public.%1$I, $1) r
          WHERE t.id = r.id AND (%3$s)',
        p_table,
        (SELECT string_agg(format('%1$I = r.%1$I', c), ', ') FROM unnest(v_cols) c),
        (SELECT string_agg(format('t.%1$I IS DISTINCT FROM r.%1$I', c), ' OR ') FROM unnest(v_cols) c))
    USING p_rows;
    GET DIAGNOSTICS v_changed = ROW_COUNT;
    RETURN v_changed;
END;
$$;

REVOKE ALL ON FUNCTION public.bulk_update(text, jsonb) FROM PUBLIC, anon, authenticated;
GRANT EXECUTE ON FUNCTION public.bulk_update(text, jsonb) TO service_role;

COMMENT ON FUNCTION public.bulk_update(text, jsonb) IS
    'Set different values on many rows of one table by id, in one call. Used by scripts/_common.py bulk_update().';
