-- =============================================================================
-- db_review_drop_backup_tables.sql — database design review (Dec 2026), fix 1.
-- Date: 2026-12-21
--
-- Drops the 21 backup tables made by content fixes from Sep 26 to Dec 16 (about 17 MB).
-- Before the drop every table was exported as gzipped JSON lines to the project folder
-- (backups/2026-12-21-db-review/, outside the database) and each file was checked
-- against the live table: same row count and same md5 over the rows.
-- To restore one: schema.sql in that folder, then load its .jsonl.gz.
-- STATUS: APPLIED to the live project 2026-12-21 (owner approved in Supabase), checked after.
-- =============================================================================

DROP TABLE IF EXISTS
    backup.apply_log_20261214,
    backup.dim_classifier_distractor_groups_20261216,
    backup.dim_classifier_noun_pairs_20261216,
    backup.dim_classifiers_20261216,
    backup.dim_counter_distractor_groups_20261216,
    backup.dim_counter_noun_pairs_20261216,
    backup.dim_counters_20261216,
    backup.exercises_measure_20261216,
    backup.old_style_words_20261113,
    backup.prestudy_followups_20261113,
    backup.questions_review_20261214,
    backup.reading_fix_20261211,
    backup.test_sentence_refs_review_20261214,
    backup.test_sentences_review_20261214,
    backup.tests_review_20261214,
    backup.user_flashcards_20261113,
    backup.user_word_ladder_20261113,
    public.dt_passage_backup_20261213,
    public.test_sentence_references_backup_20261213,
    public.tests_tier_backup_20260926,
    public.tests_tier_backup_20260927_v1;
