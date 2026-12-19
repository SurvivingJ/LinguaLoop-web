-- One call per classifier-drill round instead of one per answer
-- (efficiency review 2026-12-19). Applies update_classifier_mastery to each
-- answer in order and returns its results in the same order. An answer whose
-- update fails is returned as null and the rest still apply, matching the
-- per-answer calls, where a failed call was logged and left out.
--
-- services/drill_service.py uses it when present and falls back to the
-- per-answer calls while it is not deployed. Rollback:
-- classifier_mastery_batch_rollback.sql.

CREATE OR REPLACE FUNCTION public.update_classifier_mastery_batch(p_user_id uuid, p_items jsonb)
RETURNS jsonb
LANGUAGE plpgsql
SECURITY DEFINER
SET search_path = public, pg_temp
AS $$
DECLARE
  v_item jsonb;
  v_out  jsonb := '[]'::jsonb;
  v_res  jsonb;
BEGIN
  FOR v_item IN
    SELECT e.value
    FROM jsonb_array_elements(COALESCE(p_items, '[]'::jsonb)) WITH ORDINALITY AS e(value, ord)
    ORDER BY e.ord
  LOOP
    BEGIN
      v_res := public.update_classifier_mastery(
        p_user_id,
        (v_item->>'classifier_id')::smallint,
        COALESCE((v_item->>'is_correct')::boolean, false)
      );
    EXCEPTION WHEN OTHERS THEN
      RAISE WARNING 'update_classifier_mastery_batch: classifier % failed: %',
        v_item->>'classifier_id', SQLERRM;
      v_res := NULL;
    END;
    v_out := v_out || jsonb_build_array(v_res);
  END LOOP;
  RETURN v_out;
END;
$$;

REVOKE ALL ON FUNCTION public.update_classifier_mastery_batch(uuid, jsonb) FROM PUBLIC, anon, authenticated;
GRANT EXECUTE ON FUNCTION public.update_classifier_mastery_batch(uuid, jsonb) TO service_role;
