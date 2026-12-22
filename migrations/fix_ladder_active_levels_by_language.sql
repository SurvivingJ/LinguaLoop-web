-- Repair user_word_ladder.active_levels for Chinese (1) and Japanese (3) words.
--
-- Rows were created with English's levels or the column's all-nine default, so
-- they list levels 5 and 8. zh and ja have no exercises at those levels, and
-- ladder_ring_families() asks for a collocation answer in ring 2 when 5 is
-- listed, so such a word can never pass ring 2 (nor the stress test).
--
-- Removes 5 and 8 (and 4 and 9 for function words) and moves current_level
-- down to the nearest level left. Proper nouns and English rows are untouched.
-- updated_at is left alone on purpose. Safe to run twice.
--
-- Run after the code that writes the right levels is live.

WITH fixed AS (
    SELECT w.user_id,
           w.sense_id,
           ARRAY(
               SELECT lv FROM unnest(w.active_levels) AS lv
               WHERE lv <> ALL (CASE WHEN v.semantic_class = 'function'
                                     THEN ARRAY[4, 5, 8, 9]
                                     ELSE ARRAY[5, 8] END)
               ORDER BY lv
           ) AS levels
    FROM public.user_word_ladder w
    JOIN public.dim_word_senses s ON s.id = w.sense_id
    JOIN public.dim_vocabulary v ON v.id = s.vocab_id
    WHERE v.language_id IN (1, 3)
      AND v.semantic_class IS DISTINCT FROM 'proper'
)
UPDATE public.user_word_ladder w
SET active_levels = f.levels,
    current_level = COALESCE(
        (SELECT max(lv) FROM unnest(f.levels) AS lv WHERE lv <= w.current_level),
        f.levels[1])
FROM fixed f
WHERE w.user_id = f.user_id
  AND w.sense_id = f.sense_id
  AND cardinality(f.levels) > 0
  AND w.active_levels IS DISTINCT FROM f.levels;
