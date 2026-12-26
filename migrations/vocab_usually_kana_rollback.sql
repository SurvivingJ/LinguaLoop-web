-- Undo vocab_usually_kana.sql: the function of calibration_placement_rpcs.sql.

CREATE OR REPLACE FUNCTION public.calibration_placement_reading_exempt(
    p_lemma text, p_word_language_id smallint)
RETURNS boolean
LANGUAGE sql IMMUTABLE PARALLEL SAFE
SET search_path = public, pg_temp
AS $$
    SELECT CASE
        WHEN p_word_language_id = 1 THEN false
        WHEN p_word_language_id = 3 THEN coalesce(p_lemma ~ '^[ぁ-ゟァ-ヿー・]+$', false)
        ELSE true
    END;
$$;

REVOKE ALL ON FUNCTION public.calibration_placement_reading_exempt(text, smallint) FROM PUBLIC, anon, authenticated;
GRANT EXECUTE ON FUNCTION public.calibration_placement_reading_exempt(text, smallint) TO service_role;

ALTER TABLE public.dim_vocabulary DROP COLUMN usually_kana;
