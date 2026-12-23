-- Read-only. Run before, between and after the upload.
select
  count(distinct vocab_id) filter (where source_ref like 'claude-code:hsk-pack%') as pack_words,
  count(*) filter (where source_ref like 'claude-code:hsk-pack%') as pack_rows,
  count(*) filter (where source_ref like 'claude-code:hsk-pack%' and pronunciation is null) as no_reading,
  (select count(*) from (select vocab_id from dim_word_senses where source_ref like 'claude-code:hsk-pack%'
                         group by vocab_id having count(*) <> 4) q) as incomplete_words,
  count(distinct vocab_id) filter (where source_ref = 'claude-code:hsk-gaps v1') as already_live_words,
  pg_size_pretty(pg_database_size(current_database())) as database_size
from dim_word_senses;

-- Words of this pack that already have a Chinese meaning from somewhere else (paste the lemmas of worklist.json).
-- select v.lemma, s.definition, s.source_ref from dim_vocabulary v join dim_word_senses s on s.vocab_id = v.id
-- where v.language_id = 1 and s.definition_language_id = 1 and s.definition_level = 'standard'
--   and s.source_ref not like 'claude-code:hsk-pack%'
--   and v.lemma in (select x->>'lemma' from jsonb_array_elements('<worklist.json>'::jsonb) x);
