-- =============================================================================
-- dt_transactional_save.sql — ADR-061: a graded Dual Translation submission is written
-- by ONE transaction, and a repair session with its items by ONE transaction.
-- Date: 2026-12-18   Task: TASK-1206 (code review 2026-11-22; owner decision 2026-12-18: yes)
-- Spec: wiki/decisions/ADR-061-one-transactional-write-per-dt-submission.md
--
-- STATUS: APPLIED to the live project (kpfqrjtfxmujzolwsvdq) 2026-12-19 with the owner's go-ahead; verified:
-- three functions, ACL {postgres=X/postgres,service_role=X/postgres}, search_path pinned, and a rolled-back
-- smoke test on live (two attempts on one passage both saved, a repeat of the first refused, nothing left).
-- This had to be applied BEFORE deploying the Python that calls it. There is no switch and no old write
-- path: with the functions absent, every submit fails with an error that names this file (the
-- grade is not stored; the learner's retry grades again). The functions are new, so applying them
-- first changes nothing for the code that is live now.
--
-- What it adds (nothing existing is changed or dropped):
--   * dt_json_insert(table, rows, fixed)      internal: insert a JSON array of rows into one of
--                                             three whitelisted tables, naming only the columns
--                                             the rows carry (what PostgREST does), unknown keys
--                                             ignored; returns the new ids in row order.
--   * dt_save_graded_submission(...)          takes a per-submission advisory lock, then, in one
--                                             transaction: returns {saved:false} if a dt_grade
--                                             already exists (the stored grade wins, nothing is
--                                             written, the loser's reproduction is NOT stored);
--                                             else writes the reproduction, the dt_error_instance
--                                             rows and the dt_grade. Any failure rolls all of it
--                                             back: no orphan error rows, no grade without errors.
--   * dt_save_repair_session(session, items)  under its own per-submission lock: returns the
--                                             existing session row or creates it; inserts the
--                                             items only while the session has none. Session and
--                                             items commit together, so a session without items
--                                             can no longer be left by a failed items insert, and
--                                             two racing calls cannot insert the items twice.
--
-- Grader calls stay outside the transaction (they are slow). A second worker still waits at the
-- lock AFTER its own grading call, so a cross-worker duplicate submit can still pay the grader
-- twice (ADR-061, "Decision"); it can no longer corrupt or duplicate any row.
--
-- VERIFY BEFORE (expect 0 rows):
--   SELECT proname FROM pg_proc WHERE pronamespace = 'public'::regnamespace
--    AND proname IN ('dt_json_insert', 'dt_save_graded_submission', 'dt_save_repair_session');
--
-- VERIFY AFTER (expect 3 rows, each {postgres=X/postgres,service_role=X/postgres}):
--   SELECT proname, proacl FROM pg_proc WHERE pronamespace = 'public'::regnamespace
--    AND proname IN ('dt_json_insert', 'dt_save_graded_submission', 'dt_save_repair_session');
--
-- Rollback: migrations/dt_transactional_save_rollback.sql. Run it only together with reverting the Python
-- that calls these functions (nothing falls back: submits would fail while the functions are absent).
-- =============================================================================

BEGIN;

-- -----------------------------------------------------------------------------
-- Internal helper. Columns = the union of the keys present in the rows, intersected with the
-- table's real columns (minus id): the same statement PostgREST builds for a bulk insert, and
-- a key that is not a column is ignored (so a database one migration behind still saves).
-- Missing keys in a row become NULL, like PostgREST's default_to_null. p_fixed is merged into
-- every row and wins over the row's own value.
-- -----------------------------------------------------------------------------
CREATE OR REPLACE FUNCTION public.dt_json_insert(
    p_table text, p_rows jsonb, p_fixed jsonb DEFAULT '{}'::jsonb)
RETURNS bigint[]
LANGUAGE plpgsql
SET search_path = public, pg_temp
AS $fn$
DECLARE
    v_insert_cols text;
    v_select_cols text;
    v_ids bigint[];
BEGIN
    IF p_table NOT IN ('dt_error_instance', 'dt_repair_session', 'dt_repair_item') THEN
        RAISE EXCEPTION 'dt_json_insert: table % is not allowed', p_table;
    END IF;
    IF p_rows IS NULL OR jsonb_typeof(p_rows) <> 'array' OR jsonb_array_length(p_rows) = 0 THEN
        RETURN ARRAY[]::bigint[];
    END IF;

    SELECT string_agg(format('%I', a.attname), ', ' ORDER BY a.attnum),
           string_agg(format('p.%I', a.attname), ', ' ORDER BY a.attnum)
      INTO v_insert_cols, v_select_cols
      FROM pg_attribute a
     WHERE a.attrelid = format('public.%I', p_table)::regclass
       AND a.attnum > 0 AND NOT a.attisdropped AND a.attname <> 'id'
       AND EXISTS (
            SELECT 1
              FROM jsonb_array_elements(p_rows) AS e(r)
             CROSS JOIN LATERAL jsonb_object_keys(e.r || p_fixed) AS k
             WHERE k = a.attname);

    IF v_insert_cols IS NULL THEN
        RAISE EXCEPTION 'dt_json_insert: no column of % in the rows', p_table;
    END IF;

    EXECUTE format(
        'WITH ins AS ('
        '  INSERT INTO public.%1$I (%2$s)'
        '  SELECT %3$s'
        '    FROM jsonb_array_elements($1) WITH ORDINALITY AS e(r, n)'
        '   CROSS JOIN LATERAL jsonb_populate_record(NULL::public.%1$I, e.r || $2) AS p'
        '   ORDER BY e.n'
        '  RETURNING id)'
        ' SELECT coalesce(array_agg(id ORDER BY id), ARRAY[]::bigint[]) FROM ins',
        p_table, v_insert_cols, v_select_cols)
      INTO v_ids
      USING p_rows, p_fixed;
    RETURN v_ids;
END;
$fn$;

REVOKE ALL ON FUNCTION public.dt_json_insert(text, jsonb, jsonb) FROM PUBLIC, anon, authenticated;
GRANT EXECUTE ON FUNCTION public.dt_json_insert(text, jsonb, jsonb) TO service_role;

-- -----------------------------------------------------------------------------
-- One graded submission: reproduction + error rows + grade, all or nothing.
-- p_errors: JSON array of dt_error_instance rows (without submission_id; it is set here);
-- empty or NULL for a repeat (its errors live in grader_trace.repeat) and for a clean grade.
-- -----------------------------------------------------------------------------
CREATE OR REPLACE FUNCTION public.dt_save_graded_submission(
    p_submission_id bigint,
    p_reproduction text,
    p_idempotency_key text,
    p_errors jsonb,
    p_scores jsonb,
    p_overall_band smallint,
    p_diff jsonb,
    p_grader_trace jsonb)
RETURNS jsonb
LANGUAGE plpgsql
SET search_path = public, pg_temp
AS $fn$
DECLARE
    v_error_ids bigint[];
BEGIN
    PERFORM pg_advisory_xact_lock(
        hashtextextended('dt_save_graded_submission:' || p_submission_id::text, 0));

    IF EXISTS (SELECT 1 FROM public.dt_grade WHERE submission_id = p_submission_id) THEN
        RETURN jsonb_build_object('saved', false);
    END IF;

    UPDATE public.dt_submission
       SET reproduction = p_reproduction,
           idempotency_key = p_idempotency_key
     WHERE id = p_submission_id;
    IF NOT FOUND THEN
        RAISE EXCEPTION 'dt_submission % not found', p_submission_id USING ERRCODE = 'P0002';
    END IF;

    v_error_ids := public.dt_json_insert(
        'dt_error_instance', p_errors, jsonb_build_object('submission_id', p_submission_id));

    INSERT INTO public.dt_grade (submission_id, scores, overall_band, diff, grader_trace)
    VALUES (p_submission_id, p_scores, p_overall_band, p_diff, p_grader_trace);

    RETURN jsonb_build_object('saved', true, 'error_ids', to_jsonb(v_error_ids));
END;
$fn$;

REVOKE ALL ON FUNCTION public.dt_save_graded_submission(bigint, text, text, jsonb, jsonb, smallint, jsonb, jsonb)
    FROM PUBLIC, anon, authenticated;
GRANT EXECUTE ON FUNCTION public.dt_save_graded_submission(bigint, text, text, jsonb, jsonb, smallint, jsonb, jsonb)
    TO service_role;

-- -----------------------------------------------------------------------------
-- One repair session with its items. p_session: the dt_repair_session row to create (must name
-- submission_id); p_items: JSON array of dt_repair_item rows WITHOUT session_id.
-- An existing session for the submission is returned as it is; its items are inserted only
-- while it has none (the re-plan of a session whose items insert once failed).
-- -----------------------------------------------------------------------------
CREATE OR REPLACE FUNCTION public.dt_save_repair_session(p_session jsonb, p_items jsonb)
RETURNS jsonb
LANGUAGE plpgsql
SET search_path = public, pg_temp
AS $fn$
DECLARE
    v_submission_id bigint := (p_session ->> 'submission_id')::bigint;
    v_session public.dt_repair_session%ROWTYPE;
    v_created boolean := false;
    v_new_id bigint;
    v_items_inserted integer := 0;
BEGIN
    IF v_submission_id IS NULL THEN
        RAISE EXCEPTION 'dt_save_repair_session: session.submission_id is required';
    END IF;

    PERFORM pg_advisory_xact_lock(
        hashtextextended('dt_save_repair_session:' || v_submission_id::text, 0));

    SELECT * INTO v_session FROM public.dt_repair_session WHERE submission_id = v_submission_id;
    IF NOT FOUND THEN
        v_new_id := (public.dt_json_insert('dt_repair_session', jsonb_build_array(p_session)))[1];
        SELECT * INTO v_session FROM public.dt_repair_session WHERE id = v_new_id;
        v_created := true;
    END IF;

    IF NOT EXISTS (SELECT 1 FROM public.dt_repair_item WHERE session_id = v_session.id) THEN
        v_items_inserted := coalesce(array_length(
            public.dt_json_insert('dt_repair_item', p_items,
                                  jsonb_build_object('session_id', v_session.id)), 1), 0);
    END IF;

    RETURN jsonb_build_object('session', to_jsonb(v_session),
                              'created', v_created,
                              'items_inserted', v_items_inserted);
END;
$fn$;

REVOKE ALL ON FUNCTION public.dt_save_repair_session(jsonb, jsonb) FROM PUBLIC, anon, authenticated;
GRANT EXECUTE ON FUNCTION public.dt_save_repair_session(jsonb, jsonb) TO service_role;

NOTIFY pgrst, 'reload schema';

COMMIT;
