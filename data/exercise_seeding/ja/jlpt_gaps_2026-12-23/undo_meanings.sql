-- Removes the meanings added by scripts/apply_ja_jlpt_pack.py and the words left without any meaning.
-- Stops and changes nothing if exercise content already points at one of them.
-- To also remove the 247 loaded on 2026-12-23, add 'claude-code:jlpt-n1 v1' to the list.
do $$
declare refs constant text[] := array['claude-code:jlpt-pack v1']; words int[];
begin
  if exists (select 1 from word_assets a join dim_word_senses s on s.id = a.sense_id where s.source_ref = any(refs))
     or exists (select 1 from exercises e join dim_word_senses s on s.id = e.word_sense_id where s.source_ref = any(refs)) then
    raise exception 'exercise content exists for these meanings: remove it first';
  end if;
  select array_agg(distinct vocab_id) into words from dim_word_senses where source_ref = any(refs);
  delete from dim_word_senses where source_ref = any(refs);
  delete from dim_vocabulary v where v.id = any(words) and v.language_id = 3 and v.created_at >= '2026-12-23'
    and not exists (select 1 from dim_word_senses s where s.vocab_id = v.id);
end $$;
