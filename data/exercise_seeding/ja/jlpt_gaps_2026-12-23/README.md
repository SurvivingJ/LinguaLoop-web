# JLPT gap pack: Japanese meanings and exercises

Meanings and exercises that the JLPT word lists (N5 to N1) still lacked in the app, ready to upload. Nothing in this
folder is in the database yet, except where it says so below. JLPT publishes no official list; the words come from the
lists in `data/sense_seeding/ja_jlpt/` (the `*_worklist.json` files).

| File | What it is |
|---|---|
| `meanings.jsonl` | One meaning per line: word, reading, part of speech, level, definitions in Japanese, English and Chinese (simple and standard), an example sentence |
| `exercises.jsonl` | One line per set of exercises: the word, how to find its live meaning, and where the set is stored |
| `new_exercises.jsonl` | Sets written for this pack (not there until the first one is written). All other sets are in `../archive/*.tar.gz` |
| `COUNTS.md` | Counts per level, and the numbers each step below must report |
| `verify.sql` | Read-only counts, to run before, between and after |
| `undo_meanings.sql` | Removes the meanings this pack added |

The words are named, not numbered, because most of them had no live id when this was written.
`scripts/apply_ja_jlpt_pack.py` finds or creates the ids. It only adds rows; it never changes or deletes one.

## Already in the database

247 N1 meanings went in on 2026-12-23 (`source_ref = 'claude-code:jlpt-n1 v1'`, `dim_vocabulary` ids 43423 to 43669). They are in
`meanings.jsonl` too; the script sees them and skips them. Their exercises are **not** in the database.
The 181 N5 and N4 meanings of `../n5n4_basics_2026-12-23/` are a separate pack with its own README and are not repeated here.

## Steps

Run from the repository root, with the app's Python packages and its usual Supabase service settings. Nothing is written without `--apply`.

1. **Look.** `python scripts/apply_ja_jlpt_pack.py status`, and run `verify.sql`. Compare with `COUNTS.md`.
2. **Meanings, dry run.** `python scripts/apply_ja_jlpt_pack.py meanings`
3. **Meanings, write.** The same with `--apply`. Learners can see new meanings at once. If it stops halfway, run it again: it goes on
   where it stopped. "left alone" means someone gave that word a meaning after this pack was written; it is not touched.
4. **Embeddings.** `python -m scripts.backfill_sense_embeddings --language 3`, then with `--apply` (needs the embedding key, costs well
   under a dollar). Some wrong answers are picked with them, so do this before the render.
5. **Exercise batches.** `python scripts/apply_ja_jlpt_pack.py exercises --out /tmp/jlpt_pack`
   writes `batch_001.core.json` and so on with the live ids. It only reads the database, and leaves out meanings that already
   have exercise content.
6. **Upload each batch**, core first, then exercises. Dry run, then again with `--apply`:
   ```
   for b in /tmp/jlpt_pack/batch_*.core.batch.json; do b=${b%.core.batch.json}
     python scripts/upload_exercises.py --stage core --source-model claude-code:fat-seed --batch-file $b.core.batch.json --answers-file $b.core.json
     python scripts/upload_exercises.py --stage exercises --no-render --source-model claude-code:fat-seed --batch-file $b.exercises.batch.json --answers-file $b.exercises.json
   done
   ```
   Keep `--no-render`: without it the script also builds the live questions with the hosted judges, which costs money.
   "above tier" warnings are expected. A full batch of 100 writes 100 core rows and 600 exercise rows. After a stop, run step 5 again with a
   new `--out` folder; it leaves out what is uploaded.
7. Run `verify.sql` again.

## Before learners see the exercises

Uploaded sets are not questions yet. They still need the judging step (stage 8, `batch-exercise-judging` skill), the render
(`exercise_stage_runner.py render`) and audio (`backfill_exercise_audio.py --language ja`). Judging by a hosted model and audio cost money;
ask the owner first.

## Database size

The owner's stop line is **480 MB** (the database was at 355 MB on 2026-12-23, and the Chinese pack shares the room). By estimate the
meanings add about 4 MB with their embeddings and the uploaded sets about 5 MB (their content goes to Storage). The rendered questions are
the large part: about 25 rows per meaning. Check `select pg_size_pretty(pg_database_size(current_database()))` after every few hundred renders.

## Undo

`undo_meanings.sql` removes the meanings and words this pack added, and stops if exercises already point at them. To undo an upload of
exercises first delete the `word_assets` rows of those senses.

## Known limits

- The stored N1 and N2 sets were written and reviewed in November 2026. All pass the uploader's own checks as of 2026-12-23 (run offline).
- The meanings and sets written for this pack had one writer and no second reader. Stage 8 is their first second opinion.
- 21 N1 sets were written for another spelling of a word the app already has (`written_as` in `exercises.jsonl`, for example わざわざ for 態々).
  They are tied to the app's word, and their sentences use the more common spelling.
