-- Undo security_close_client_reads.sql: restores the SELECT grants read from the live
-- catalog on 2026-12-22, just before it was applied. RLS policies were never changed.
-- (The inert MAINTAIN privilege some tables also carried is not restored.)
-- To open only some tables to a future client, GRANT SELECT on those tables instead.

BEGIN;

GRANT SELECT ON
  public.app_error_logs, public.calibration_anchor_blocklist, public.dim_character_components,
  public.dim_complexity_tiers, public.dim_counter_distractor_groups, public.dim_counter_noun_pairs,
  public.dim_counters, public.dim_distractor_bands, public.dim_exercise_capabilities,
  public.dim_exercise_types, public.dim_languages, public.dim_lens, public.dim_practice_modes,
  public.dim_question_types, public.dim_status, public.dim_study_plan_templates,
  public.dim_subscription_tiers, public.dim_test_types, public.dim_vocabulary,
  public.dim_word_senses, public.trusted_devices, public.user_test_intros_seen,
  public.token_transactions, public.user_tokens, public.users
TO anon, authenticated;

GRANT SELECT ON
  public.calibration_sessions, public.daily_test_load_items, public.daily_test_loads,
  public.exercise_attempts, public.question_attempt_results, public.test_attempts,
  public.user_calibration_state, public.user_exercise_sessions, public.user_flashcards,
  public.user_languages, public.user_reports, public.user_skill_rating_adjustments,
  public.user_skill_ratings, public.user_study_plans, public.user_vocabulary_knowledge,
  public.user_word_ladder, public.weekly_plan_states, public.word_quiz_results,
  public.user_exercise_history
TO authenticated;

COMMIT;
