-- ============================================================================
-- Shadowing: one audio clip per sentence line (TASK-1329, ADR-080)
-- Date: 2026-12-18
-- Spec: wiki/features/shadowing.tech.md
--
-- The shadowing drill plays one sentence, waits for the learner to say it back,
-- then moves on. A whole-passage mp3 (tests.audio_url) cannot be cut cleanly
-- into sentences, so each sentence line gets its own clip, made by
-- scripts/build_sentence_audio.py (Azure TTS, uploaded to R2).
--
-- A "line" is a sentence, or one chunk of a long sentence: services/shadowing.py
-- split_long_sentence() decides the chunks, and both the script and the API use
-- it, so chunk_idx means the same thing on both sides.
--
-- One row per (sentence, chunk, speed). text_hash is line_text_hash() of the
-- line's text when the clip was made: the API ignores a clip whose hash no longer
-- matches (the sentence was edited), and the script remakes it.
--
-- Additive: one new table, no change to existing tables or rows. Rows go when
-- their sentence row goes (ON DELETE CASCADE), e.g. when build_test_sentences.py
-- re-segments a test. The R2 objects are not deleted by this; the script
-- overwrites the same keys.
--
-- Access (ADR-034, as test_sentences): RLS on, no policies, client grants revoked;
-- the Flask app reads it with the service role.
--
-- The app works before this is applied: the API treats a missing table as "no
-- clips" and the player falls back to the device's own voice.
--
-- Rollback: shadowing_sentence_audio_rollback.sql.
-- NOT APPLIED. Apply after review.
-- ============================================================================

BEGIN;

CREATE TABLE IF NOT EXISTS public.test_sentence_audio (
    id           bigint GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    sentence_id  bigint   NOT NULL REFERENCES public.test_sentences(id) ON DELETE CASCADE,
    chunk_idx    smallint NOT NULL DEFAULT 0 CHECK (chunk_idx >= 0),
    -- Speaking rate the clip was synthesised at (SSML prosody rate): 1.0 natural, 0.75 slow.
    speed        real     NOT NULL DEFAULT 1.0 CHECK (speed > 0.25 AND speed <= 2.0),
    voice        text     NOT NULL,
    audio_url    text     NOT NULL CHECK (audio_url ~ '^https://'),
    duration_ms  integer  NOT NULL CHECK (duration_ms > 0),
    text_hash    text     NOT NULL,
    created_at   timestamptz NOT NULL DEFAULT now(),
    UNIQUE (sentence_id, chunk_idx, speed)
);

COMMENT ON TABLE public.test_sentence_audio IS
    'Shadowing: one TTS clip per sentence line (sentence or chunk) and speed. Written by scripts/build_sentence_audio.py. ADR-080.';
COMMENT ON COLUMN public.test_sentence_audio.text_hash IS
    'services/shadowing.py line_text_hash() of the line text the clip was made from; a mismatch means the clip is stale.';

ALTER TABLE public.test_sentence_audio ENABLE ROW LEVEL SECURITY;
REVOKE ALL ON public.test_sentence_audio FROM PUBLIC, anon, authenticated;
GRANT ALL ON public.test_sentence_audio TO service_role;

COMMIT;
