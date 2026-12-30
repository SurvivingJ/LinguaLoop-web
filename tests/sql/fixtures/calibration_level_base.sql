-- =============================================================================
-- calibration_level_base.sql — TEST-ONLY base schema for tests/test_calibration_level_sql.py.
-- NEVER apply to the live database. Not a migration.
-- =============================================================================
-- The tables the level-test functions read and write, cut down to the columns they use.
-- The test loads the real BKT functions and update_vocabulary_from_word_tests_batch (which
-- the level test wrote through before calibration_level_evidence.sql) from migrations/.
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

CREATE TABLE public.user_vocabulary_knowledge (
    id bigint GENERATED ALWAYS AS IDENTITY PRIMARY KEY, user_id uuid NOT NULL, sense_id integer NOT NULL,
    language_id smallint NOT NULL, p_known numeric(5,4) NOT NULL DEFAULT 0.10,
    status text NOT NULL DEFAULT 'unknown', evidence_count integer DEFAULT 0,
    word_test_correct integer DEFAULT 0, word_test_wrong integer DEFAULT 0,
    last_evidence_at timestamptz, created_at timestamptz DEFAULT now(), updated_at timestamptz DEFAULT now(),
    UNIQUE (user_id, sense_id));
