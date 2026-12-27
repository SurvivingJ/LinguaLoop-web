-- Pairs with migrations/prestudied_retry_half_weight.sql (TASK-1392). Runs on an EMPTY scratch database
-- that has the tables process_test_submission uses; never on live. Raises on the first failure.
DO $$
DECLARE
  u uuid; t uuid; q uuid; r jsonb; pre boolean; first_time boolean;
  factor numeric; seen jsonb := '{}';
BEGIN
  FOR first_time IN SELECT unnest(ARRAY[true, false]) LOOP
    FOREACH pre IN ARRAY ARRAY[false, true] LOOP
      u := gen_random_uuid(); t := gen_random_uuid(); q := gen_random_uuid();
      INSERT INTO tests (id, slug, language_id, tier, is_active) VALUES (t, t::text, 3, 'free-tier', true);
      INSERT INTO questions (id, test_id, question_id, question_text, choices, answer)
        VALUES (q, t, 'q1', '?', '["a","b"]', '"a"');
      INSERT INTO user_skill_ratings (user_id, language_id, test_type_id, elo_rating, tests_taken) VALUES (u, 3, 2, 1400, 5);
      INSERT INTO test_skill_ratings (test_id, test_type_id, elo_rating, total_attempts) VALUES (t, 2, 1400, 60);
      IF NOT first_time THEN
        -- 60 days ago with a full score: base 1.0, no bonus.
        INSERT INTO test_attempts (user_id, test_id, language_id, test_type_id, score, total_questions, percentage, created_at)
          VALUES (u, t, 3, 2, 1, 1, 100, now() - interval '61 days');
        INSERT INTO daily_test_loads (user_id, language_id, load_date, test_ids)
          VALUES (u, 3, CURRENT_DATE, jsonb_build_array(jsonb_build_object('slot_type', 'retry', 'test_id', t)));
      END IF;
      r := public.process_test_submission(u, t, 3::smallint, 2::smallint,
             jsonb_build_array(jsonb_build_object('question_id', q, 'selected_answer', 'a')),
             true, gen_random_uuid(), false, pre);
      IF NOT (r->>'success')::boolean THEN RAISE EXCEPTION 'submission failed: %', r; END IF;
      factor := (r->>'elo_reduction_factor')::numeric;
      seen := seen || jsonb_build_object(
        (CASE WHEN first_time THEN 'first' ELSE 'retry' END) || (CASE WHEN pre THEN '_pre' ELSE '' END),
        jsonb_build_object('user', r->'user_elo_change', 'test', r->'test_elo_change', 'factor', factor));
    END LOOP;
  END LOOP;
  RAISE NOTICE '%', seen;
  IF seen <> '{"first": {"user": 16, "test": -8, "factor": null}, "first_pre": {"user": 8, "test": -4, "factor": 0.5},
               "retry": {"user": 16, "test": -8, "factor": 1}, "retry_pre": {"user": 8, "test": -4, "factor": 0.5}}'::jsonb THEN
    RAISE EXCEPTION 'FAIL: %', seen;
  END IF;
  RAISE NOTICE 'PASS';
END $$;
