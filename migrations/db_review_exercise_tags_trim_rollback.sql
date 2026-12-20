-- Rollback of db_review_exercise_tags_trim.sql: copies ladder_level and semantic_class
-- back into tags from their sources. (Rewrites every row: needs the same headroom.)
UPDATE public.exercises e
   SET tags = e.tags
              || jsonb_build_object('ladder_level', e.ladder_level)
              || COALESCE((SELECT jsonb_build_object('semantic_class', v.semantic_class)
                             FROM public.dim_word_senses s
                             JOIN public.dim_vocabulary v ON v.id = s.vocab_id
                            WHERE s.id = e.word_sense_id
                              AND v.semantic_class IS NOT NULL), '{}'::jsonb)
 WHERE e.ladder_level IS NOT NULL;
