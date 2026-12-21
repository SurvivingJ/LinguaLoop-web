-- Rollback of db_review_exercise_tags_trim.sql (applied 2026-12-21 in batches).
-- Rebuilds the exact old tags from the backup tables made just before the trim; checked
-- to reproduce all 183,909 rows. Rows created after 2026-12-21 are left alone.
-- Rewrites every row: run it in batches with VACUUM between, as the trim was, if the
-- database is close to its size limit.
UPDATE public.exercises e
   SET tags = e.tags
       || CASE WHEN coalesce(p.has_ll, true) THEN jsonb_build_object('ladder_level', to_jsonb(e.ladder_level)) ELSE '{}' END
       || CASE WHEN coalesce(p.has_sc, true) THEN jsonb_build_object('semantic_class', b.semantic_class) ELSE '{}' END
       || CASE WHEN coalesce(p.has_pv, true) THEN jsonb_build_object('provenance', b.provenance) ELSE '{}' END
  FROM public.exercises e2
  LEFT JOIN backup.exercise_tags_trim_20261221_rows p ON p.id = e2.id
  LEFT JOIN backup.exercise_tags_trim_20261221 b
         ON coalesce(b.word_sense_id, -1) = coalesce(e2.word_sense_id, -1)
 WHERE e2.id = e.id
   AND e.created_at < '2026-12-21T01:10:00Z';
