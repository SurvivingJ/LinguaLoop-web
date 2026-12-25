-- Removes the meanings this pack added, and the word rows that are left with no meaning and were created with it.
-- Run before any exercises are uploaded for these words: if any point at them, it stops and changes nothing.
do $undo$
declare ids int[];
begin
  select array_agg(distinct vocab_id) into ids from dim_word_senses where source_ref like 'claude-code:work-pack%';
  if exists (select 1 from dim_word_senses s join exercises x on x.word_sense_id = s.id where s.source_ref like 'claude-code:work-pack%')
     or exists (select 1 from dim_word_senses s join word_assets a on a.sense_id = s.id where s.source_ref like 'claude-code:work-pack%') then
    raise exception 'exercises already use these meanings: nothing was changed';
  end if;
  delete from dim_word_senses where source_ref like 'claude-code:work-pack%';
  delete from dim_vocabulary v where v.id = any(ids) and v.created_at >= '2026-12-25'
    and not exists (select 1 from dim_word_senses s where s.vocab_id = v.id);
end $undo$;
