-- NOT APPLIED. Spanish (language_code 'es', id 5): the language row, the exercise types it adds and
-- its row per exercise type. From data/language_packs/es/profile.json; review it, move it to
-- migrations/ and apply it as step 1 of wiring/tasks.md.
--
-- The language goes in INACTIVE: test generation and the nightly calibration loop over the active
-- languages and must not meet Spanish before the code knows it. Section 4c switches it on.
--
-- Rows for new types are inserted disabled (no generator, renderer or tests yet). So are the two
-- collocation types: without a checked list of partners they can never be filled, and the nightly
-- coverage job would then ask for every word again and again (ladder_collocation_disable_zh_ja.sql).
-- This is the Italian file (../../it/wiring/pending_language.sql) without `auxiliary_choice`; that
-- file explains the columns at length.
--
-- Safe to run twice. A second run leaves is_active, is_enabled and voices set by hand as they are.

BEGIN;

-- ---------------------------------------------------------------------------
-- 0. Guard: id 5 and code 'es' must be free, or already be this row.
-- ---------------------------------------------------------------------------
DO $$
DECLARE
    v_code text;
    v_id   smallint;
BEGIN
    SELECT language_code INTO v_code FROM public.dim_languages WHERE id = 5;
    IF v_code IS NOT NULL AND v_code <> 'es' THEN
        RAISE EXCEPTION 'dim_languages.id = 5 is already language_code=%; '
            'choose another id and change it in profile.json, config.py and this file', v_code;
    END IF;

    SELECT id INTO v_id FROM public.dim_languages WHERE language_code = 'es';
    IF v_id IS NOT NULL AND v_id <> 5 THEN
        RAISE EXCEPTION 'language_code=es already exists with id=% (expected 5)', v_id;
    END IF;
END $$;

-- ---------------------------------------------------------------------------
-- 1. dim_languages row (inactive until go-live, section 4c)
--    Voices: two Azure neural voices, one female and one male, from the
--    profile. NOT checked against the live Azure voice list (tasks.md, step 1).
--    grammar_check_enabled = false: no Spanish grammar tooling is wired.
-- ---------------------------------------------------------------------------
INSERT INTO public.dim_languages
    (id, language_code, language_name, native_name, iso_639_1, iso_639_3,
     is_active, display_order, tts_voice_ids, tts_speed, grammar_check_enabled)
VALUES
    (5, 'es', 'Spanish', 'Español', 'es', 'spa',
     false, 5,
     '["es-ES-ElviraNeural", "es-MX-DaliaNeural"]'::jsonb,
     1.0, false)
ON CONFLICT (id) DO UPDATE SET
    language_code = EXCLUDED.language_code,
    language_name = EXCLUDED.language_name,
    native_name   = EXCLUDED.native_name,
    iso_639_1     = EXCLUDED.iso_639_1,
    iso_639_3     = EXCLUDED.iso_639_3,
    display_order = EXCLUDED.display_order,
    tts_voice_ids = CASE
        WHEN public.dim_languages.tts_voice_ids IS NULL
          OR public.dim_languages.tts_voice_ids = '[]'::jsonb
          OR public.dim_languages.tts_voice_ids @> '["alloy"]'::jsonb
        THEN EXCLUDED.tts_voice_ids
        ELSE public.dim_languages.tts_voice_ids
    END,
    tts_speed     = COALESCE(public.dim_languages.tts_speed, EXCLUDED.tts_speed),
    updated_at    = now();

-- The id was written explicitly: move the id sequence past it so that the
-- next language inserted without an id does not collide with 5.
SELECT setval(
    pg_get_serial_sequence('public.dim_languages', 'id'),
    GREATEST((SELECT max(id) FROM public.dim_languages), 1)
);

-- ---------------------------------------------------------------------------
-- 2. dim_exercise_types: the five types Spanish adds.
--    Family and expected_seconds follow the analogue each one replaces:
--      stress_position        <- tone_id_word       (form_recognition, 15 s)
--      article_match          <- classifier_match   (form_production, 45 s)
--      conjugation_form       <- classifier_match   (form_production, 45 s)
--      government_match       <- counter_match      (form_production, 45 s)
--      preposition_selection  <- particle_selection (form_production, 45 s)
--    context_class: the four deterministic types are a property of the word
--    (no sentence), preposition_selection is anchored to a core sentence.
--    Three of the context-free types produce MORE THAN ONE distinct question
--    per word (article_match has four modes, conjugation_form many cells,
--    government_match one item per government row), so they must NOT be added
--    to the one-per-word unique index; see step 13 of the Italian list.
-- ---------------------------------------------------------------------------
INSERT INTO public.dim_exercise_types (type_code, family, expected_seconds, context_class)
VALUES
    ('stress_position',       'form_recognition', 15, 'context_free'),
    ('article_match',         'form_production',  45, 'context_free'),
    ('conjugation_form',      'form_production',  45, 'context_free'),
    ('government_match',      'form_production',  45, 'context_free'),
    ('preposition_selection', 'form_production',  45, 'context_bearing')
ON CONFLICT (type_code) DO NOTHING;

-- ---------------------------------------------------------------------------
-- 3. dim_exercise_capabilities: language 5 = Spanish.
--    Columns and conventions as in migrations/dim_exercise_capabilities.sql.
--    pos_classes / ladder_level / generator / requires are the profile's
--    ladder rows, unchanged. The trailing comment is the profile's status.
-- ---------------------------------------------------------------------------
INSERT INTO public.dim_exercise_capabilities
    (language_id, type_code, pos_classes, ladder_level, generator, requires, judge_key, is_enabled)
VALUES
    -- L1 phonetic_recognition: distractors are b/v, r/rr, n/ñ and stress neighbours
    (5, 'phonetic_recognition', ARRAY['all'], 1, 'llm', ARRAY['p1_sentences','tts'], 'l1_distractor', true),  -- adapt

    -- L2 definition_match: deterministic same-tier sampler
    (5, 'definition_match', ARRAY['all'], 2, 'deterministic', ARRAY['same_tier_senses'], NULL, true),  -- reuse

    -- L3 cloze_completion: distractors must match gender, number and first sound of the answer
    (5, 'cloze_completion', ARRAY['all'], 3, 'llm', ARRAY['p1_sentences'], 'cloze', true),  -- adapt

    -- L3 translation (Spanish <-> learner's language): false friends forced in as distractors;
    -- nouns answered with their article. false_friends_dict is a language-level flag (header).
    (5, 'tl_nl_translation', ARRAY['all'], 3, 'llm', ARRAY['p1_sentences','nl_gloss','false_friends_dict'], 'translation_uniqueness', true),  -- adapt
    (5, 'nl_tl_translation', ARRAY['all'], 3, 'llm', ARRAY['p1_sentences','nl_gloss','false_friends_dict'], 'translation_uniqueness', true),  -- adapt

    -- L4 cloze_typed: accents are significant, a wrong accent is reported as an accent error
    (5, 'cloze_typed', ARRAY['concrete','abstract','action','property'], 4, 'deterministic', ARRAY['cloze_asset'], NULL, true),  -- adapt

    -- L4 morphology_slot: verbs, adjectives and nouns (plural formation lives here)
    (5, 'morphology_slot', ARRAY['concrete','abstract','action','property'], 4, 'llm', ARRAY['morph_forms>=2','inflecting_pos'], 'sentence_validity', true),  -- adapt

    -- L4 word_family: carried over from English (decidir / decisión / decidido)
    (5, 'word_family', ARRAY['abstract','action','property'], 4, 'llm', ARRAY['morph_forms>=2'], 'word_family', true),  -- adapt

    -- L5 collocation_gap_fill: DISABLED until the collocations dictionary is the grounding
    -- source for language 5 (header, EXCEPTION). Concrete nouns included (tener hambre).
    (5, 'collocation_gap_fill', ARRAY['abstract','action','property','concrete'], 5, 'llm', ARRAY['primary_collocate','collocations_dict'], 'collocation', false),  -- adapt

    -- L6 semantic_discrimination / synonym_antonym_match
    (5, 'semantic_discrimination', ARRAY['all'], 6, 'llm', ARRAY['p1_definition'], 'sentence_validity', true),  -- reuse
    (5, 'synonym_antonym_match', ARRAY['abstract','action','property'], 6, 'llm', ARRAY['sense_embedding'], 'relation', true),  -- reuse

    -- L7 spot_incorrect_sentence: one error on the target, of a kind English speakers make
    (5, 'spot_incorrect_sentence', ARRAY['all'], 7, 'llm', ARRAY['p1_sentences'], 'sentence_validity', true),  -- adapt

    -- L8 collocation_repair: DISABLED for the same reason as L5
    (5, 'collocation_repair', ARRAY['abstract','action','property','concrete'], 8, 'llm', ARRAY['primary_collocate','collocations_dict'], 'collocation', false),  -- adapt

    -- L9 jumbled_sentence: split on spaces only (al and del are one tile), at most eight tiles
    (5, 'jumbled_sentence', ARRAY['concrete','abstract','action','property'], 9, 'deterministic', ARRAY['p1_sentences'], NULL, true),  -- adapt

    -- Flashcards and speed round: non-ladder (ladder_level NULL)
    (5, 'text_flashcard', ARRAY['all'], NULL, 'deterministic', ARRAY['p1_sentences'], NULL, true),  -- reuse
    (5, 'listening_flashcard', ARRAY['all'], NULL, 'deterministic', ARRAY['p1_sentences','tts'], NULL, true),  -- reuse
    (5, 'timed_speed_round', ARRAY['all'], NULL, 'deterministic', ARRAY['same_tier_senses'], NULL, true),  -- reuse

    -- New for Spanish: inserted DISABLED; each is enabled by its own task (section 4a).
    -- L1 stress_position: tap the stressed syllable; analogue of tone_id_word
    (5, 'stress_position', ARRAY['all'], 1, 'deterministic', ARRAY['pronunciation','tts'], NULL, false),  -- new
    -- L4 article_match: article from noun_gender; analogue of classifier_match
    (5, 'article_match', ARRAY['concrete','abstract'], 4, 'deterministic', ARRAY['noun_gender_dict'], NULL, false),  -- new
    -- L4 conjugation_form: one paradigm cell without a sentence, from verb_conjugation
    (5, 'conjugation_form', ARRAY['action'], 4, 'deterministic', ARRAY['verb_conjugation_dict'], NULL, false),  -- new
    -- L4 government_match: the preposition a head word takes, from verb_government
    (5, 'government_match', ARRAY['action','property','abstract'], 4, 'deterministic', ARRAY['verb_government_dict'], NULL, false),  -- new
    -- L4 preposition_selection: authored per sentence; analogue of particle_selection
    (5, 'preposition_selection', ARRAY['concrete','abstract','action','property'], 4, 'llm', ARRAY['p1_sentences'], 'preposition', false)  -- new
ON CONFLICT (language_id, type_code) DO UPDATE SET
    pos_classes  = EXCLUDED.pos_classes,
    ladder_level = EXCLUDED.ladder_level,
    generator    = EXCLUDED.generator,
    requires     = EXCLUDED.requires,
    judge_key    = EXCLUDED.judge_key;
    -- is_enabled is deliberately NOT re-asserted: see the header.

COMMIT;

-- ============================================================================
-- 4. LATER. Each statement is run when its own work is merged and checked.
--    Left commented out so that running this file end to end enables nothing.
-- ============================================================================

-- 4a. Enable a new type once its generator, renderer and tests are merged and
--     the same row is flipped in services/vocabulary_ladder/config.py
--     _CAPABILITY_SPEC (tests/test_capability_matrix.py pins the two together).
--
-- UPDATE public.dim_exercise_capabilities SET is_enabled = true
--  WHERE language_id = 5 AND type_code = 'stress_position';
-- UPDATE public.dim_exercise_capabilities SET is_enabled = true
--  WHERE language_id = 5 AND type_code = 'article_match';
-- UPDATE public.dim_exercise_capabilities SET is_enabled = true
--  WHERE language_id = 5 AND type_code = 'conjugation_form';
-- UPDATE public.dim_exercise_capabilities SET is_enabled = true
--  WHERE language_id = 5 AND type_code = 'government_match';
-- UPDATE public.dim_exercise_capabilities SET is_enabled = true
--  WHERE language_id = 5 AND type_code = 'preposition_selection';

-- 4b. Enable the collocation levels once the reviewed collocations dictionary
--     is registered as the grounding source for language 5.
--
-- UPDATE public.dim_exercise_capabilities SET is_enabled = true
--  WHERE language_id = 5 AND type_code IN ('collocation_gap_fill', 'collocation_repair');

-- 4c. Go-live: the language becomes visible to test generation, the
--     nightly calibration and the language picker.
--
-- UPDATE public.dim_languages SET is_active = true, updated_at = now() WHERE id = 5;

-- ============================================================================
-- Verification (run manually after applying sections 0 to 3)
-- ============================================================================
-- SELECT id, language_code, language_name, native_name, is_active, tts_voice_ids
--   FROM public.dim_languages WHERE id = 5;
--   -- expect: 5 | es | Spanish | Español | f | ["es-ES-ElviraNeural", "es-MX-DaliaNeural"]
--
-- SELECT count(*) AS es_rows,
--        count(*) FILTER (WHERE is_enabled)     AS enabled,
--        count(*) FILTER (WHERE NOT is_enabled) AS disabled
--   FROM public.dim_exercise_capabilities WHERE language_id = 5;
--   -- expect: 22 | 15 | 7   (7 = five new types + the two collocation levels)
--
-- SELECT type_code FROM public.dim_exercise_capabilities
--  WHERE language_id = 5 AND generator <> 'deterministic' AND judge_key IS NULL;
--   -- expect: no rows (judge_key is NULL only for deterministic generators)
--
-- SELECT c.type_code FROM public.dim_exercise_capabilities c
--   LEFT JOIN public.dim_exercise_types t USING (type_code)
--  WHERE c.language_id = 5 AND t.type_code IS NULL;
--   -- expect: no rows
--
-- The ladder Spanish runs today (enabled rows only), by semantic class:
-- SELECT cls, array_agg(DISTINCT ladder_level ORDER BY ladder_level) AS levels
--   FROM public.dim_exercise_capabilities,
--        unnest(ARRAY['concrete','abstract','action','property','function']) AS cls
--  WHERE language_id = 5 AND is_enabled AND ladder_level IS NOT NULL
--    AND (pos_classes @> ARRAY[cls] OR pos_classes @> ARRAY['all'])
--  GROUP BY cls ORDER BY cls;
--   -- expect: concrete/abstract/action/property -> {1,2,3,4,6,7,9}; function -> {1,2,3,6,7}
-- ============================================================================
