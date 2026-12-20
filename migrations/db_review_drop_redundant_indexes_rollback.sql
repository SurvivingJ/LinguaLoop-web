-- Rollback of db_review_drop_redundant_indexes.sql: the 20 indexes as they were on 2026-12-21.

CREATE INDEX IF NOT EXISTS idx_word_assets_valid ON public.word_assets USING btree (sense_id, asset_type) WHERE (is_valid = true);
CREATE INDEX IF NOT EXISTS idx_word_assets_sense ON public.word_assets USING btree (sense_id);
CREATE INDEX IF NOT EXISTS idx_exercises_source ON public.exercises USING btree (source_type);
CREATE INDEX IF NOT EXISTS idx_exercises_tier ON public.exercises USING btree (complexity_tier);
CREATE INDEX IF NOT EXISTS idx_exercises_active ON public.exercises USING btree (is_active) WHERE (is_active = true);
CREATE INDEX IF NOT EXISTS idx_exercises_collocation ON public.exercises USING btree (corpus_collocation_id) WHERE (corpus_collocation_id IS NOT NULL);
CREATE INDEX IF NOT EXISTS idx_senses_source ON public.dim_word_senses USING btree (source);
CREATE INDEX IF NOT EXISTS idx_test_sentences_test_idx ON public.test_sentences USING btree (test_id, idx);
CREATE INDEX IF NOT EXISTS idx_vocab_language ON public.dim_vocabulary USING btree (language_id);
CREATE INDEX IF NOT EXISTS idx_test_sentence_references_sentence ON public.test_sentence_references USING btree (sentence_id, l1_language_id);
CREATE INDEX IF NOT EXISTS idx_questions_test_id ON public.questions USING btree (test_id);
CREATE INDEX IF NOT EXISTS idx_test_skill_ratings_test_id ON public.test_skill_ratings USING btree (test_id);
CREATE INDEX IF NOT EXISTS idx_user_classifier_mastery_user ON public.user_classifier_mastery USING btree (user_id);
CREATE INDEX IF NOT EXISTS idx_user_skill_ratings_user_id ON public.user_skill_ratings USING btree (user_id);
CREATE INDEX IF NOT EXISTS idx_users_email ON public.users USING btree (email);
CREATE INDEX IF NOT EXISTS idx_dt_card_user ON public.dt_card USING btree (user_id);
CREATE INDEX IF NOT EXISTS idx_weekly_plan_states_user_lang ON public.weekly_plan_states USING btree (user_id, language_id, week_start_date DESC);
CREATE INDEX IF NOT EXISTS idx_dim_test_types_code ON public.dim_test_types USING btree (type_code);
CREATE INDEX IF NOT EXISTS idx_dim_languages_code ON public.dim_languages USING btree (language_code);
CREATE INDEX IF NOT EXISTS idx_daily_loads_lookup ON public.daily_test_loads USING btree (user_id, language_id, load_date);
