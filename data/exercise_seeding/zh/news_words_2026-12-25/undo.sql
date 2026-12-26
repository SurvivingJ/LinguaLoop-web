-- Removes the exercise content written by scripts/apply_zh_hsk_exercises.py.
-- Stops and changes nothing if questions have already been rendered from it: remove those first.
-- Their content files in Storage (word_assets.content_path) stay behind; they are small and do no harm.
do $$
declare model constant text := 'claude-code:news-exercise-pack v1';
begin
  if exists (select 1 from exercises e join word_assets a on a.sense_id = e.word_sense_id where a.model_used = model) then
    raise exception 'exercises were already rendered from this pack: remove them first';
  end if;
  delete from word_assets where model_used = model;
end $$;
