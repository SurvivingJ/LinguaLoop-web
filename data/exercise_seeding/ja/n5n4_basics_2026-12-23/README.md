# N5 and N4 basics: exercises for 181 Japanese meanings (uploaded and judged, not rendered)

Exercise content for 181 basic meanings (N5: 104, N4: 77) that had none: 10 example sentences each and two sets of
questions, 1,252 in all. The meanings themselves went live in `dim_word_senses` on 2026-12-23. The exercises have **not** been rendered.

**Status, 2026-12-25.** The 1,267 `word_assets` rows are uploaded, so do not upload again. Stage 8 judging is done and saved in
`08_render_judges.json`. Embeddings are not done (the OpenRouter key had expired). Before `render`, two things that
`requirements.txt` does not provide must be present, or those questions are silently left out and the render cannot be repeated:

- the spaCy model `ja_core_news_sm` (3.8.0), for the jumbled-sentence questions;
- `data/content_builds/phonetic_trie/ja_mora_trie.pkl`, built by `python scripts/build_ja_mora_trie.py`, for the listening questions.

| File | What it is |
|---|---|
| `07_upload/batch_001.core.batch.json` + `batch_001.core.json` | Stage `core`: example sentences and word forms |
| `07_upload/batch_001.exercises.batch.json` + `batch_001.exercises.json` | Stage `exercises`: the questions |
| `senses.csv` | The 181 senses: live `sense_id`, word, reading, place among the word's meanings, JLPT level, definition |
| `prompts.json` | Language only; the stage runner needs the file |
| `verify.sql` | Read-only counts to run before, between and after |

`sense_id` is the live `dim_word_senses.id` of the Japanese standard row, so nothing has to be matched or remapped.

## Before you start

- Run from the repository root with the app's Python packages and its usual Supabase service settings in the environment.
- Run `verify.sql`. It must return `senses = 181`, `asset_rows = 0` and `exercise_senses = 0`. If `senses` is lower, a meaning was changed or
  removed after this was written: stop and ask the owner. If the other two are not 0, someone has already started: do not upload twice.
- The database's stop line is 480 MB (it was at 350 MB on 2026-12-23). This upload and render add roughly 2 MB, by estimate.

## Upload (nothing is written without `--apply`)

Set `U=data/exercise_seeding/ja/n5n4_basics_2026-12-23/07_upload`.

1. Core, dry run. It must end with `DRY RUN — 181 sense(s) would be written`.
   ```
   python scripts/upload_exercises.py --stage core --source-model claude-code:fat-seed --batch-file $U/batch_001.core.batch.json --answers-file $U/batch_001.core.json
   ```
2. The same command with `--apply`. It must end with `Wrote 181 asset(s) for 181 sense(s)`.
3. Exercises, dry run.
   ```
   python scripts/upload_exercises.py --stage exercises --no-render --source-model claude-code:fat-seed --batch-file $U/batch_001.exercises.batch.json --answers-file $U/batch_001.exercises.json
   ```
4. The same command with `--apply`. It must end with `Wrote 1086 asset(s) for 181 sense(s)`.
5. Run `verify.sql` again: `asset_rows = 1267`, `asset_senses = 181`.

Keep `--no-render`. Without it the script also builds the live questions straight away with the hosted judges, which costs money.
Before the render, steps 2 and 4 can be repeated: they overwrite the same rows. "above tier" warnings are expected and do not block anything.

## What is still needed before learners see the exercises

1. **Embeddings.** The 181 meanings have none yet, and some wrong answers are picked with them:
   `python -m scripts.backfill_sense_embeddings --language 3`, then again with `--apply`. Needs the embedding key and costs well under a cent.
   It also fills any other Japanese sense that lacks one. The 15 new words also have no frequency score:
   `python scripts/backfill_zipf_scores.py --language ja`, then with `--apply`.
2. **Judging (stage 8).** `python scripts/exercise_stage_runner.py prepare data/exercise_seeding/ja/n5n4_basics_2026-12-23 --stage 8`, then answer the
   requests in a fresh context with the `batch-exercise-judging` skill, then `collect` with the same arguments. An offline run gave 1,086 requests in
   109 files.
3. **Render.** `python scripts/exercise_stage_runner.py render data/exercise_seeding/ja/n5n4_basics_2026-12-23` is a dry run; add `--apply` to publish.
   From then on learners can get the exercises. Render refuses a sense that already has exercises, so it cannot publish twice.
4. **Audio.** `python scripts/backfill_exercise_audio.py --language ja` (dry run by default) for the listening items. It covers every Japanese
   item without audio, not only these.

## Known limits

- One writer drafted and reviewed everything. No independent reviewer has read it, so stage 8 is the first second opinion.
- Level 1 (phonetic) is declined on purpose: for Japanese the renderer builds it. No synonym or antonym items were written.
- 来る, 一緒, 十, シャツ and ソフト were drafted too but left out, because they gained exercises before these meanings went live.
- The batch file carries no prompt texts, so `exercise_stage_runner.py` stages 1 to 6 do not work on this folder. They are not needed.

## Undo the upload

Before the render, delete the 1,267 `word_assets` rows of these senses. After the render, delete their `exercises` rows first.
