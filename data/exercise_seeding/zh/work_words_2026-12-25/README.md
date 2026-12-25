# Chinese for work: 469 exercise sets for data, economics and finance words

The same kind of pack as `../hsk_exercises_2026-12-23/`, for words outside the HSK list. Nothing here is in the database yet.

| Topic | New words with meanings | Exercise sets |
|---|---|---|
| Data analyst (`data`) | 97 | 129 |
| Economics (`economics`) | 129 | 136 |
| Finance (`finance`) | 198 | 204 |
| Total | 424 | 469 |

One set covers one meaning: ten example sentences and two versions of the questions. Everything the HSK exercise pack's README says about the
later steps, database size and undo holds here too, with `--pack work` added to every call of the script.

1. **Meanings first:** upload `data/sense_seeding/zh_work/` as its README says.
2. **Look:** `python scripts/apply_zh_hsk_exercises.py status --pack work` must show 469 in the pack. Run `verify.sql`.
3. **Dry run:** `python scripts/apply_zh_hsk_exercises.py write --pack work`. It checks every set with the app's own validators.
4. **Write:** the same with `--apply`. `--level data`, `--level economics` or `--level finance` writes one topic. In all 3,283 `word_assets` rows.
5. Run `verify.sql` again: `pack_sets = 469`, `pack_rows = 3283`.

Learners see nothing new after this. Embeddings, judging (`judging --pack work --out /tmp/work_judging`), render and audio follow as in the HSK pack.

`undo.sql` removes what step 4 wrote, and stops if questions have already been rendered from it.

Known limits: one writer, no second reader and no specialist. The sets pass the app's own validators, run offline. One meaning per word.
