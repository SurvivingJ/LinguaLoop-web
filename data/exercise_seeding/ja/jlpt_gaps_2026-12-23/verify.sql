-- Read-only. Expected numbers are in COUNTS.md.
select pg_size_pretty(pg_database_size(current_database())) as database_size,
  (select count(distinct (vocab_id, sense_rank)) from dim_word_senses where source_ref = 'claude-code:jlpt-n1 v1') as loaded_2026_12_23,
  (select count(distinct (vocab_id, sense_rank)) from dim_word_senses where source_ref = 'claude-code:jlpt-pack v1') as pack_meanings,
  (select count(*) from dim_word_senses where source_ref = 'claude-code:jlpt-pack v1') as pack_rows,
  (select count(distinct sense_id) from word_assets where language_id = 3 and asset_type = 'prompt1_core') as ja_senses_with_core,
  (select count(*) from word_assets where language_id = 3) as ja_asset_rows;
