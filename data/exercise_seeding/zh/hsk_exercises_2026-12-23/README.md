# HSK exercise pack: Chinese exercise sets that the app does not have yet

Exercise content for words of the official HSK list (2021 standard, levels 1 to 9) that had no exercises on 2026-12-23. Nothing in
this folder is in the database yet. `COUNTS.md` has the numbers per level and the few entries left out.

One set covers one meaning of a word: ten example sentences, and two versions (A and B) of the questions. The questions are choosing the
word by sound, filling a gap, finding the wrong use, fixing a wrong sentence, choosing the sentence partner, and synonyms or antonyms where a
true pair exists. Sentences are in Chinese and all explanations are in English.

| File | What it is |
|---|---|
| `stored_sets.csv` | Sets written and reviewed in November 2026 but never uploaded: live `sense_id`, word, level, definition. Their content is in `../archive/payload_all_writes.tar.gz` and `payload_restored_writes.tar.gz` |
| `corrections.jsonl` | Corrected parts that replace the archived ones, from a second reading on 2026-12-23 |
| `new_sets.jsonl` | Sets written for this pack, whole. `definition` names the meaning where it had no live id yet |
| `already_loaded.csv` | Meanings whose content has been in the database since October but never got questions. Nothing to upload: the `judging` step below picks them up with the rest |
| `COUNTS.md` | Counts per level, and the numbers each step must report |
| `verify.sql`, `undo.sql` | Read-only counts; and the way back |

`scripts/apply_zh_hsk_exercises.py` does the work. It adds only: a meaning that already has exercise content is skipped, never overwritten.

## Steps

Run from the repository root, with the app's Python packages and its usual Supabase service settings in the environment (no keys are stored here).
Nothing is written without `--apply`, and every step can be run again after a stop.

1. **Meanings first.** Upload `data/sense_seeding/zh_hsk/` as its README says, if that is not done. Sets for words that are not live
   yet are reported as "meaning not live" and wait; the rest can go ahead.
2. **Look.** `python scripts/apply_zh_hsk_exercises.py status`, and run `verify.sql`. Compare with `COUNTS.md`.
3. **Dry run.** `python scripts/apply_zh_hsk_exercises.py write`. It loads and checks every set with the app's own validators.
4. **Write**, most basic levels first: `python scripts/apply_zh_hsk_exercises.py write --level 1 --level 2 --level 3 --apply`, then the other
   levels. It reads every hundred sets back and stops at the first gap. `--limit 100` writes a small first part.
5. Run `verify.sql` again: `pack_rows` must be 7 times `pack_sets`.

Learners see nothing new after this.

## Before learners see the exercises

1. **Embeddings.** `python -m scripts.backfill_sense_embeddings --language 1`, then with `--apply`. Some wrong answers are picked with them.
   It needs the embedding key and costs well under a dollar.
2. **Judging (stage 8).** `python scripts/apply_zh_hsk_exercises.py judging --out /tmp/hsk_judging` writes run folders of 100 meanings. For each one:
   `python scripts/exercise_stage_runner.py prepare /tmp/hsk_judging/run_001 --stage 8`, answer the requests in a fresh context with the
   `batch-exercise-judging` skill, then `collect` with the same arguments. Repeat until `prepare` says every request has an answer.
3. **Render.** `python scripts/exercise_stage_runner.py render /tmp/hsk_judging/run_001` is a dry run; add `--apply` to publish. Render refuses a
   meaning that already has questions, so it cannot publish twice.
4. **Audio.** `python scripts/backfill_exercise_audio.py --language zh` (dry run by default) for the listening questions. Audio costs money: ask
   the owner first.

## Database size

The owner's stop line is **480 MB** (the database was at 359 MB on 2026-12-23, before any of the packs). By estimate a stored set adds about 4 KB
to the database (seven small rows; the content itself, about 7 KB, goes to Storage). The rendered questions are the large part: about 25 rows per
meaning. Check `select pg_size_pretty(pg_database_size(current_database()))` after every few hundred renders, and stop at the line.

Measured on 26 December with the news pack: a stored set added about 13 KB, not 4, about half of it old content files that nothing points at (see
`../news_words_2026-12-25/README.md`). Since 27 December a set's rows are written with one content file, so the old-file half of that no
longer applies. The rate has not been measured again: write a small part first and check the size.

## Undo

`undo.sql` removes everything the script wrote, and stops if questions have already been rendered from it. Class, IPA and word forms that the script
filled in on empty fields stay.

## Known limits

- The November sets passed a review by a second model then. For this pack all of them were read once more (gap-filling options, wrong-use and
  wrong-sentence questions), by one reader, on 2026-12-23 to 25. About 9% needed a correction. Some wrong answers are plainly silly rather than
  tempting; they are safe but easy. Stage 8 is the next check.
- Sets in `new_sets.jsonl` had one writer and no second reader. They pass the app's own validators, run offline.
- One meaning per word. A word with several meanings has exercises for its first one only.
