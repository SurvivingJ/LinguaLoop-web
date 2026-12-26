# Chinese news tests: 1,512 exercise sets

Exercises for the words of the 100 tests in `data/offline_tests/zh-2026-12-25-news/` that had none in the app and none in
`../hsk_exercises_2026-12-23/` or `../work_words_2026-12-25/`. The same kind of pack as those two. **Nothing here is in the database.**

| Topic of the tests | New meanings | Meanings already in the app | Sets |
|---|---|---|---|
| Economics (`economics`) | 472 | 183 | 655 |
| Finance (`finance`) | 407 | 115 | 522 |
| Data (`data`) | 247 | 88 | 335 |
| Total | 1,126 | 386 | 1,512 |

One set covers one meaning: ten example sentences and two versions of the questions.

| File | What it is |
|---|---|
| `src/*.txt` | The hand-written source, one block per word |
| `build.py`, `words.json`, `readings.txt` | Turns `src/` into `new_sets.jsonl` and `../../../sense_seeding/zh_news/rows/news.psv`. Needs `pypinyin` and `dragonmapper`; run it after any edit |
| `new_sets.jsonl` | The sets as the upload script reads them |
| `verify.sql`, `undo.sql` | Read-only counts; and the way back |

## Upload

Everything the HSK exercise pack's README says about the later steps and undo holds here too, with `--pack news` added to every call of the script.

1. **Meanings first:** upload `data/sense_seeding/zh_news/` as its README says.
2. **Look:** `python scripts/apply_zh_hsk_exercises.py status --pack news` must show 1,512 in the pack. Run `verify.sql`.
3. **Dry run:** `python scripts/apply_zh_hsk_exercises.py write --pack news`. It checks every set with the app's own validators.
4. **Write:** the same with `--apply`. `--level economics`, `--level finance` or `--level data` writes one topic. In all 10,584 `word_assets` rows.
5. Run `verify.sql` again: `pack_sets = 1512`, `pack_rows = 10584`.

Learners see nothing new after this. Embeddings, judging (`judging --pack news --out /tmp/news_judging`), render and audio follow as in the HSK pack.

**Database size.** 373 MB on 26 December, stop line 480 MB. By estimate: 8 MB for the meanings, 6 MB for the stored sets, and 10 to 16 MB once all
are rendered. The HSK and work packs use the same room.

The tests themselves are a separate upload (`data/offline_tests/zh-2026-12-25-news/`). Upload the words first, so that the tests' words resolve.

## Checked, and not checked

- All 1,512 sets pass the app's own validators, run offline (`tests/test_apply_zh_hsk_exercises.py`). Nothing was written and no judge has run.
- The writer re-read parts of the work and replaced broken sentences and "errors" that were in fact acceptable Chinese. There was no second reader
  and no native speaker.

## Known weaknesses

- **About half of the wrong-use sentences (level 6) are too easy.** Of 9,072, about 4,800 drop the word into a place that needs a different kind
  of word, such as a food or a piece of clothing (`她把市中心穿在身上。`). The app's own prompt for this level asks for mistakes a learner could
  plausibly make. The work pack uses the same style. Rewriting them is the main thing to improve before learners see this level.
- Some spot-the-error items built on an added 着 or 过 may be acceptable to some native speakers.
- Level 1 (hear and pick) is left out, as in the work pack.
- One meaning per word.
