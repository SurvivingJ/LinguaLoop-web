-- Removes the 175 words loaded on 23 December 2026 (source_ref 'claude-code:hsk-gaps v1'): 156 new word rows, and the
-- meanings of 19 words that had a row but no meaning. Only on the owner's word. Uses the table backup.hsk_draft_20261223.
do $undo$
begin
  if exists (select 1 from dim_word_senses s join exercises x on x.word_sense_id = s.id where s.source_ref = 'claude-code:hsk-gaps v1') then
    raise exception 'exercises already use these meanings: nothing was changed';
  end if;
  delete from dim_word_senses where source_ref = 'claude-code:hsk-gaps v1';
  update dim_vocabulary v set part_of_speech = b.old_pos, lemma_traditional = b.old_trad
    from backup.hsk_draft_20261223 b where b.vid = v.id and b.status = 'live' and not b.is_new;
  delete from dim_vocabulary v using backup.hsk_draft_20261223 b
    where b.vid = v.id and b.status = 'live' and b.is_new
      and not exists (select 1 from dim_word_senses s where s.vocab_id = v.id);
end $undo$;
