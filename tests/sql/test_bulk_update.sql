-- Pairs with migrations/bulk_update_rpc.sql. Rollback-only; leaves nothing behind.
--   psql "$DATABASE_URL" -v ON_ERROR_STOP=1 -f tests/sql/test_bulk_update.sql
BEGIN;

CREATE TABLE public._bulk_t (
    id uuid PRIMARY KEY, name text NOT NULL, ids integer[], score real, doc jsonb, untouched text DEFAULT 'keep');
INSERT INTO public._bulk_t (id, name, ids, score, doc)
SELECT ('00000000-0000-0000-0000-00000000000' || g)::uuid, 'n' || g, ARRAY[g], g + 0.1, jsonb_build_object('g', g)
  FROM generate_series(1, 4) g;

CREATE FUNCTION pg_temp.refused(p_table text, p_rows jsonb) RETURNS text LANGUAGE plpgsql AS $$
BEGIN
    PERFORM public.bulk_update(p_table, p_rows);
    RETURN NULL;
EXCEPTION WHEN OTHERS THEN RETURN SQLSTATE;
END $$;

DO $$
DECLARE
    a text := '00000000-0000-0000-0000-000000000001'; b text := '00000000-0000-0000-0000-000000000002';
    n integer; x text;
BEGIN
    -- different values, every type, null clears; the id that does not exist is ignored
    n := public.bulk_update('_bulk_t', jsonb_build_array(
        jsonb_build_object('id', a, 'name', 'it''s "漢字" %I', 'ids', '[7,8]'::jsonb, 'score', 4.21, 'doc', '[["a",null]]'::jsonb),
        jsonb_build_object('id', b, 'name', 'two', 'ids', NULL, 'score', NULL, 'doc', '{}'::jsonb),
        jsonb_build_object('id', '00000000-0000-0000-0000-000000000009', 'name', 'x', 'ids', NULL, 'score', NULL, 'doc', NULL)));
    IF n <> 2 THEN RAISE EXCEPTION 'FAIL 1: % rows changed, want 2', n; END IF;
    PERFORM 1 FROM public._bulk_t WHERE id = a::uuid AND name = 'it''s "漢字" %I' AND ids = '{7,8}' AND score = 4.21::real
        AND doc = '[["a",null]]' AND untouched = 'keep';
    IF NOT FOUND THEN RAISE EXCEPTION 'FAIL 2: row a'; END IF;
    PERFORM 1 FROM public._bulk_t WHERE id = b::uuid AND name = 'two' AND ids IS NULL AND score IS NULL;
    IF NOT FOUND THEN RAISE EXCEPTION 'FAIL 3: row b'; END IF;
    IF (SELECT count(*) FROM public._bulk_t WHERE name = 'n' || ids[1]) <> 2 THEN RAISE EXCEPTION 'FAIL 4: other rows changed'; END IF;

    -- equal values are not rewritten
    n := public.bulk_update('_bulk_t', jsonb_build_array(jsonb_build_object('id', a, 'score', 4.21),
                                                         jsonb_build_object('id', b, 'score', 1)));
    IF n <> 1 THEN RAISE EXCEPTION 'FAIL 5: % rows changed, want 1', n; END IF;
    IF public.bulk_update('_bulk_t', '[]') <> 0 THEN RAISE EXCEPTION 'FAIL 6: empty list'; END IF;

    x := concat_ws(',',
        COALESCE(pg_temp.refused('_bulk_t', jsonb_build_array(jsonb_build_object('id', a, 'name', 'q'), jsonb_build_object('id', b, 'score', 1))), 'ok'),
        COALESCE(pg_temp.refused('_bulk_t', jsonb_build_array(jsonb_build_object('id', a, 'name', 'q'), jsonb_build_object('id', b, 'name', 'q', 'score', 1))), 'ok'),
        COALESCE(pg_temp.refused('_bulk_t', jsonb_build_array(jsonb_build_object('name', 'q'))), 'ok'),
        COALESCE(pg_temp.refused('_bulk_t', jsonb_build_array(jsonb_build_object('id', a))), 'ok'),
        COALESCE(pg_temp.refused('_bulk_t', jsonb_build_array(jsonb_build_object('id', a, 'name', 'q'), jsonb_build_object('id', a, 'name', 'r'))), 'ok'),
        COALESCE(pg_temp.refused('_bulk_t', jsonb_build_array(jsonb_build_object('id', a, 'nam', 'q'))), 'ok'),
        COALESCE(pg_temp.refused('_bulk_t', jsonb_build_array(jsonb_build_object('id', b, 'name', NULL))), 'ok'),
        COALESCE(pg_temp.refused('_bulk_t; drop table x', jsonb_build_array(jsonb_build_object('id', a, 'name', 'q'))), 'ok'),
        COALESCE(pg_temp.refused('_bulk_t', '{"id": 1}'), 'ok'));
    IF x <> '22023,22023,22023,22023,22023,42703,23502,42P01,22023' THEN RAISE EXCEPTION 'FAIL 7: refusals %', x; END IF;

    IF has_function_privilege('anon', 'public.bulk_update(text,jsonb)', 'execute')
       OR has_function_privilege('authenticated', 'public.bulk_update(text,jsonb)', 'execute')
       OR NOT has_function_privilege('service_role', 'public.bulk_update(text,jsonb)', 'execute') THEN
        RAISE EXCEPTION 'FAIL 8: grants';
    END IF;
    RAISE NOTICE 'PASS bulk_update';
END $$;

ROLLBACK;
