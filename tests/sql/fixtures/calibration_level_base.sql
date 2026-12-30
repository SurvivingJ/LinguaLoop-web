-- =============================================================================
-- calibration_level_base.sql — TEST-ONLY base schema for tests/test_calibration_level_sql.py.
-- NEVER apply to the live database. Not a migration.
-- =============================================================================
-- The tables the level-test functions read, cut down to the columns they use, plus a
-- recorder in place of the knowledge-model batch function: the tests check what is
-- sent to it, not the BKT arithmetic (tests of bkt_word_test_batch own that).
-- =============================================================================
DO $$
DECLARE r text;
BEGIN
  FOREACH r IN ARRAY ARRAY['anon', 'authenticated', 'service_role'] LOOP
    IF NOT EXISTS (SELECT 1 FROM pg_roles WHERE rolname = r) THEN EXECUTE format('CREATE ROLE %I', r); END IF;
  END LOOP;
END $$;

CREATE TABLE public.dim_vocabulary (
    id integer PRIMARY KEY, language_id smallint NOT NULL, lemma text NOT NULL, frequency_rank real);
CREATE TABLE public.dim_word_senses (
    id integer PRIMARY KEY, vocab_id integer NOT NULL REFERENCES public.dim_vocabulary(id),
    definition_language_id smallint NOT NULL, definition_level text NOT NULL DEFAULT 'standard',
    sense_rank smallint NOT NULL DEFAULT 1, definition text, pronunciation text,
    word_language_id smallint);
CREATE TABLE public.calibration_sessions (
    id uuid PRIMARY KEY DEFAULT gen_random_uuid(), user_id uuid NOT NULL,
    word_language_id smallint NOT NULL, definition_language_id smallint NOT NULL,
    mode text NOT NULL DEFAULT 'definition', started_at timestamptz NOT NULL DEFAULT now(),
    ended_at timestamptz, items_served integer NOT NULL DEFAULT 0,
    items_answered integer NOT NULL DEFAULT 0, items_correct integer NOT NULL DEFAULT 0,
    bkt_applied_at timestamptz);
CREATE TABLE public.calibration_responses (
    id bigserial PRIMARY KEY,
    session_id uuid NOT NULL REFERENCES public.calibration_sessions(id) ON DELETE CASCADE,
    user_id uuid NOT NULL, anchor_sense_id integer NOT NULL, anchor_vocab_id integer NOT NULL,
    anchor_zipf real, zipf_band smallint, chosen_sense_id integer, is_correct boolean,
    latency_ms integer, served_at timestamptz NOT NULL DEFAULT now(), answered_at timestamptz);
CREATE TABLE public.calibration_anchor_pool (
    word_language_id smallint NOT NULL, definition_language_id smallint NOT NULL,
    sense_id integer NOT NULL, vocab_id integer NOT NULL, lemma text NOT NULL,
    definition text, pronunciation text, zipf real, zipf_band smallint,
    has_embedding boolean NOT NULL DEFAULT true, has_pronunciation boolean NOT NULL DEFAULT false);
CREATE TABLE public.calibration_anchor_blocklist (sense_id integer PRIMARY KEY);
CREATE TABLE public.calibration_distractor_cache (
    anchor_sense_id integer NOT NULL, mode text NOT NULL, sense_ids integer[] NOT NULL,
    similarities real[], freq_tiers smallint[] NOT NULL, built_at timestamptz NOT NULL DEFAULT now(),
    PRIMARY KEY (anchor_sense_id, mode));

CREATE TABLE public.test_evidence (n bigserial, user_id uuid, sense_id integer, is_correct boolean);
CREATE FUNCTION public.update_vocabulary_from_word_tests_batch(
    p_user_id uuid, p_language_id smallint, p_results jsonb)
RETURNS TABLE (out_sense_id integer) LANGUAGE sql AS $$
    INSERT INTO public.test_evidence (user_id, sense_id, is_correct)
    SELECT p_user_id, (r ->> 'sense_id')::integer, (r ->> 'is_correct')::boolean
      FROM jsonb_array_elements(p_results) r
    RETURNING sense_id;
$$;
