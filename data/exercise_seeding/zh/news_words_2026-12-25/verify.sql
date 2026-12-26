-- Read-only. Run before, between and after. Expected numbers are in README.md.
select pg_size_pretty(pg_database_size(current_database())) as database_size,
  (select count(distinct sense_id) from word_assets where model_used = 'claude-code:news-exercise-pack v1') as pack_sets,
  (select count(*) from word_assets where model_used = 'claude-code:news-exercise-pack v1') as pack_rows,
  (select count(distinct sense_id) from word_assets where language_id = 1 and asset_type = 'prompt1_core') as zh_senses_with_content,
  (select count(distinct e.word_sense_id) from exercises e join word_assets a on a.sense_id = e.word_sense_id
     where a.model_used = 'claude-code:news-exercise-pack v1') as pack_senses_rendered;
