-- =============================================================================
-- db_review_drop_redundant_indexes.sql — database design review (Dec 2026), fix 2.
-- Date: 2026-12-21
--
-- Drops 20 indexes that repeat another index (same columns, or a leading prefix of a
-- unique key) or are almost never used, about 14 MB. Each line says why. Fewer indexes
-- on exercises also means 8 index writes per exercise insert instead of 12.
-- idx_vocab_lemma_lookup is kept: it repeats uq_vocab_lemma but serves LIKE 'x%' searches.
-- STATUS: APPLIED to the live project 2026-12-21 (owner approved in Supabase), checked after.
-- Rollback: db_review_drop_redundant_indexes_rollback.sql recreates all 20.
-- =============================================================================

DROP INDEX IF EXISTS public.idx_word_assets_valid;  -- same columns as word_assets_sense_id_asset_type_key
DROP INDEX IF EXISTS public.idx_word_assets_sense;  -- prefix of word_assets_sense_id_asset_type_key
DROP INDEX IF EXISTS public.idx_exercises_source;  -- one value on every row; 58 uses
DROP INDEX IF EXISTS public.idx_exercises_tier;  -- 6 values; 4 uses
DROP INDEX IF EXISTS public.idx_exercises_active;  -- 99% of rows match; 42 uses
DROP INDEX IF EXISTS public.idx_exercises_collocation;  -- column empty on every row; never used
DROP INDEX IF EXISTS public.idx_senses_source;  -- two values; 181 uses
DROP INDEX IF EXISTS public.idx_test_sentences_test_idx;  -- same columns as test_sentences_test_id_idx_key
DROP INDEX IF EXISTS public.idx_vocab_language;  -- prefix of uq_vocab_lemma
DROP INDEX IF EXISTS public.idx_test_sentence_references_sentence;  -- same columns as uq_test_sentence_references_active (partial: is_active); kept rows are mostly active
DROP INDEX IF EXISTS public.idx_questions_test_id;  -- prefix of unique_question_per_test
DROP INDEX IF EXISTS public.idx_test_skill_ratings_test_id;  -- prefix of test_skill_ratings_test_type_key
DROP INDEX IF EXISTS public.idx_user_classifier_mastery_user;  -- prefix of the primary key
DROP INDEX IF EXISTS public.idx_user_skill_ratings_user_id;  -- prefix of user_skill_ratings_user_lang_type_key
DROP INDEX IF EXISTS public.idx_users_email;  -- same column as users_email_key
DROP INDEX IF EXISTS public.idx_dt_card_user;  -- prefix of idx_dt_card_due; never used
DROP INDEX IF EXISTS public.idx_weekly_plan_states_user_lang;  -- same columns as the primary key (scanned backwards)
DROP INDEX IF EXISTS public.idx_dim_test_types_code;  -- same column as dim_test_types_type_code_key
DROP INDEX IF EXISTS public.idx_dim_languages_code;  -- same column as dim_languages_language_code_key
DROP INDEX IF EXISTS public.idx_daily_loads_lookup;  -- same columns as daily_test_loads_user_id_language_id_load_date_key
