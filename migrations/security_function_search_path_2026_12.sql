-- Fix the search_path of the 61 public functions that had none
-- (code review 2026-12-11, item 9; Supabase advisor function_search_path_mutable).
-- APPLIED 2026-12-13: the 56 ALTERs; the VERIFY AFTER query returns exactly the 5 inlined functions.
--
-- ALTER FUNCTION ... SET only adds a setting: bodies, owners and ACLs are
-- unchanged, and each function's body stays canonical in the file that
-- defined it (nothing to archive).
--
-- Checked 2026-12-12 against the live database:
--   * the list is every public function with no search_path setting that is
--     not owned by an extension (61);
--   * no body names another schema (auth, extensions, storage, cron, net,
--     vault, ...), calls a function or uses a type that exists only outside
--     public/pg_catalog, or uses a vector/pgcrypto/pg_trgm/unaccent operator.
--     So `public, pg_temp` resolves everything they reference.
--
-- Five are left out ON PURPOSE (commented out at the bottom). They are
-- one-expression SQL functions that Postgres inlines into their callers
-- (checked with EXPLAIN VERBOSE). A SET clause stops inlining: measured on
-- the live server, 100k calls went from 26 ms to 411 ms (0.26 -> 4.1 us per
-- call). They run once per row in get_practice_session, get_session_senses,
-- get_review_ahead_items, knowledge_report_summary/_words and
-- calibration_ability. When inlined, their names are resolved under the
-- caller's fixed search_path; they reference only built-ins and
-- bkt_apply_decay (fixed below). Uncomment them to clear the advisor fully.
--
-- PL/pgSQL functions pay ~0.4 us per call for the setting (measured).

BEGIN;

ALTER FUNCTION public.apply_jev_retier(jsonb) SET search_path = public, pg_temp;
ALTER FUNCTION public.bkt_apply_decay(numeric, timestamp with time zone, numeric) SET search_path = public, pg_temp;
ALTER FUNCTION public.bkt_apply_decay(numeric, timestamp with time zone, real, integer) SET search_path = public, pg_temp;
ALTER FUNCTION public.bkt_apply_lapse_penalty(uuid, integer) SET search_path = public, pg_temp;
ALTER FUNCTION public.bkt_contextual_inference(uuid, smallint, integer[], numeric) SET search_path = public, pg_temp;
ALTER FUNCTION public.bkt_infer_from_frequency(uuid, smallint, integer, numeric) SET search_path = public, pg_temp;
ALTER FUNCTION public.bkt_phase_thresholds() SET search_path = public, pg_temp;
ALTER FUNCTION public.bkt_phase(numeric) SET search_path = public, pg_temp;
ALTER FUNCTION public.bkt_status(numeric) SET search_path = public, pg_temp;
ALTER FUNCTION public.bkt_update_comprehension(numeric, boolean) SET search_path = public, pg_temp;
ALTER FUNCTION public.bkt_update_exercise(numeric, boolean, text) SET search_path = public, pg_temp;
ALTER FUNCTION public.bkt_update_word_test(numeric, boolean) SET search_path = public, pg_temp;
ALTER FUNCTION public.bkt_update(numeric, boolean, numeric, numeric) SET search_path = public, pg_temp;
ALTER FUNCTION public.calculate_elo_rating(integer, integer, numeric, integer, numeric) SET search_path = public, pg_temp;
ALTER FUNCTION public.calculate_volatility_multiplier(integer, date, numeric) SET search_path = public, pg_temp;
ALTER FUNCTION public.calibration_display_pronunciation(text, smallint) SET search_path = public, pg_temp;
ALTER FUNCTION public.create_user_dependencies() SET search_path = public, pg_temp;
ALTER FUNCTION public.definition_head_glosses(text) SET search_path = public, pg_temp;
ALTER FUNCTION public.dictation_max_words(integer) SET search_path = public, pg_temp;
ALTER FUNCTION public.exercise_type_phase_weight(text, text) SET search_path = public, pg_temp;
ALTER FUNCTION public.fsrs_schedule_review(real, real, date, integer, integer, text, integer, date) SET search_path = public, pg_temp;
ALTER FUNCTION public.get_model_for_task(text, smallint) SET search_path = public, pg_temp;
ALTER FUNCTION public.get_prompt_template(character varying, integer) SET search_path = public, pg_temp;
ALTER FUNCTION public.get_session_senses(uuid, smallint, integer, integer, integer) SET search_path = public, pg_temp;
ALTER FUNCTION public.get_top_collocations_for_sources(integer[], double precision, integer) SET search_path = public, pg_temp;
ALTER FUNCTION public.irt_compute_user_theta(uuid, smallint) SET search_path = public, pg_temp;
ALTER FUNCTION public.ladder_compute_p_known(jsonb) SET search_path = public, pg_temp;
ALTER FUNCTION public.ladder_compute_priority(integer, text, jsonb, timestamp with time zone, text) SET search_path = public, pg_temp;
ALTER FUNCTION public.ladder_get_ring(integer) SET search_path = public, pg_temp;
ALTER FUNCTION public.ladder_graduate(uuid, integer, real, smallint) SET search_path = public, pg_temp;
ALTER FUNCTION public.ladder_pass_gate(uuid, integer, text) SET search_path = public, pg_temp;
ALTER FUNCTION public.ladder_record_attempt(uuid, integer, uuid, boolean, boolean, integer, smallint, text, integer, text) SET search_path = public, pg_temp;
ALTER FUNCTION public.ladder_ring_families(integer, integer[]) SET search_path = public, pg_temp;
ALTER FUNCTION public.new_word_minutes(smallint) SET search_path = public, pg_temp;
ALTER FUNCTION public.new_words_effective(integer, text) SET search_path = public, pg_temp;
ALTER FUNCTION public.new_words_for_day(integer, numeric) SET search_path = public, pg_temp;
ALTER FUNCTION public.practice_unified_score(numeric, numeric, numeric, numeric, date, real, date, numeric, numeric, numeric, numeric, numeric) SET search_path = public, pg_temp;
ALTER FUNCTION public.resolve_plan_timezone(text) SET search_path = public, pg_temp;
ALTER FUNCTION public.review_governor_level(numeric, numeric) SET search_path = public, pg_temp;
ALTER FUNCTION public.semdisc_note_is_vague(text) SET search_path = public, pg_temp;
ALTER FUNCTION public.shared_prefix_len(text, text) SET search_path = public, pg_temp;
ALTER FUNCTION public.sync_exercise_history() SET search_path = public, pg_temp;
ALTER FUNCTION public.test_time_estimate(text, integer) SET search_path = public, pg_temp;
ALTER FUNCTION public.test_time_estimate(text) SET search_path = public, pg_temp;
ALTER FUNCTION public.tests_containing_sense(integer, integer) SET search_path = public, pg_temp;
ALTER FUNCTION public.tier_to_phase(text) SET search_path = public, pg_temp;
ALTER FUNCTION public.tier_window_for_p_known(numeric) SET search_path = public, pg_temp;
ALTER FUNCTION public.touch_user_study_plans_updated_at() SET search_path = public, pg_temp;
ALTER FUNCTION public.update_skill_attempts_count() SET search_path = public, pg_temp;
ALTER FUNCTION public.update_test_attempts_count() SET search_path = public, pg_temp;
ALTER FUNCTION public.update_updated_at_column() SET search_path = public, pg_temp;
ALTER FUNCTION public.update_user_vocab_stats() SET search_path = public, pg_temp;
ALTER FUNCTION public.update_vocabulary_from_test(uuid, smallint, jsonb) SET search_path = public, pg_temp;
ALTER FUNCTION public.update_vocabulary_from_word_test(uuid, integer, boolean, smallint, text) SET search_path = public, pg_temp;
ALTER FUNCTION public.update_vocabulary_from_word_tests_batch(uuid, smallint, jsonb) SET search_path = public, pg_temp;
ALTER FUNCTION public.week_start_for(date) SET search_path = public, pg_temp;

COMMIT;

-- Inlined on purpose; uncomment to set them too (see above):
-- ALTER FUNCTION public.bkt_effective_p_known(numeric, timestamp with time zone, real, integer) SET search_path = public, pg_temp;
-- ALTER FUNCTION public.bkt_effective_p_known(numeric, timestamp with time zone) SET search_path = public, pg_temp;
-- ALTER FUNCTION public.calibration_band_midpoint(smallint) SET search_path = public, pg_temp;
-- ALTER FUNCTION public.calibration_zipf_band(real) SET search_path = public, pg_temp;
-- ALTER FUNCTION public.ladder_get_family(integer) SET search_path = public, pg_temp;

-- VERIFY AFTER (expect 5 rows: the inlined functions above, or 0 if uncommented):
--   SELECT p.oid::regprocedure FROM pg_proc p
--   WHERE p.pronamespace = 'public'::regnamespace AND p.prokind IN ('f','p')
--     AND NOT EXISTS (SELECT 1 FROM unnest(coalesce(p.proconfig,'{}')) c WHERE c LIKE 'search_path=%')
--     AND NOT EXISTS (SELECT 1 FROM pg_depend d WHERE d.objid = p.oid AND d.deptype = 'e');
--
-- ROLLBACK: ALTER FUNCTION public.<sig> RESET search_path; for each line above.
