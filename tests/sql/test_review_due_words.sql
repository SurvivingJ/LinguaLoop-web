-- Pairs with migrations/review_due_words.sql (TASK-1394). Runs on an EMPTY scratch database that has the
-- tables and helper functions the two functions use; never on live. Raises on the first failure.
DO $$
DECLARE u uuid := gen_random_uuid(); g jsonb; b jsonb; d date := public.review_today();
BEGIN
  INSERT INTO dim_vocabulary (id, language_id) SELECT i, 3 FROM generate_series(1, 5) i;
  INSERT INTO dim_word_senses (id, vocab_id) SELECT i, i FROM generate_series(1, 5) i;
  -- 1: drill session 2, overdue (4 exercises), and a due card. 2: last drill session (7), due today.
  -- 3: card overdue. 4: card due tomorrow. 5: brand-new drill word.
  INSERT INTO user_word_ladder (user_id, sense_id, word_state, intro_stage, intro_due_date, intro_history) VALUES
    (u, 1, 'intro', 2, d - 1, '[]'), (u, 2, 'intro', 5, d, '[]'), (u, 5, 'intro', 1, d, '[]');
  INSERT INTO user_flashcards (user_id, sense_id, language_id, due_date) VALUES
    (u, 1, 3, d), (u, 3, 3, d - 2), (u, 4, 3, d + 1);
  g := public.review_governor_state(u, 3::smallint, d);
  IF (g->>'due_items')::int <> 12 OR (g->>'overdue_items')::int <> 5
     OR (g->>'due_words')::int <> 3 OR (g->>'overdue_words')::int <> 2 THEN
    RAISE EXCEPTION 'FAIL governor counts: %', g; END IF;
  b := public.practice_due_breakdown(u, 3::smallint, d);
  IF (b->>'drill')::int <> 2 OR (b->>'flashcards')::int <> 1 OR b->'ladder' <> '[]'::jsonb THEN
    RAISE EXCEPTION 'FAIL breakdown: a drill word with a due card counts once: %', b; END IF;
  INSERT INTO user_study_plans (user_id, language_id, excluded_modules) VALUES (u, 3, ARRAY['practice']);
  g := public.review_governor_state(u, 3::smallint, d);
  IF (g->>'due_words')::int <> 0 OR (g->>'overdue_words')::int <> 0 THEN
    RAISE EXCEPTION 'FAIL governor with practice excluded: %', g; END IF;
  RAISE NOTICE 'PASS review_due_words';
END $$;
