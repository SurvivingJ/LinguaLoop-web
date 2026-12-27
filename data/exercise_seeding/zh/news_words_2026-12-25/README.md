# Chinese news tests: 1,771 exercise sets

Exercises for the words of the 100 tests in `data/offline_tests/zh-2026-12-25-news/` that had none in the app and none in
`../hsk_exercises_2026-12-23/` or `../work_words_2026-12-25/`. The same kind of pack as those two.

**Uploaded on 26 December 2026: 1,770 sets (12,390 `word_assets` rows)**, all complete, with their meanings. Only `函` is left: upload the HSK
meanings, then run `write --pack news --apply`. Not done yet: embeddings, judging, render and audio, so learners see no exercises.

| Topic of the tests | New meanings | Meanings already in the app | Sets |
|---|---|---|---|
| Economics (`economics`) | 509 | 270 | 779 |
| Finance (`finance`) | 422 | 168 | 590 |
| Data (`data`) | 269 | 133 | 402 |
| Total | 1,200 | 571 | 1,771 |

One set covers one meaning: ten example sentences and two versions of the questions.

Of the 571, one meaning is not in the app yet: `函` takes its meaning from the HSK pack (`../../../sense_seeding/zh_hsk/`), so upload that first.

**Left out on purpose (13):**
- Fragments and parts of names that the word splitter produced: 修水, 外差, 出点, 型基金, 素心, 广发, 批货, 收盘报, 链断裂, 比特.
- Pieces of coffee names whose meaning stored in the app is wrong: 阿拉比 (sense 10441), 罗布 (10443, defined as robbery) and 斯塔 (10444,
  defined as NATO). They come from 阿拉比卡 and 罗布斯塔. Those three rows are worth fixing in the app whether or not this pack is uploaded.

| File | What it is |
|---|---|
| `src/*.txt` | The hand-written source, one block per word |
| `build.py`, `words.json`, `readings.txt` | Turns `src/` into `new_sets.jsonl` and `../../../sense_seeding/zh_news/rows/news.psv`. Needs `pypinyin` and `dragonmapper`; run it after any edit |
| `new_sets.jsonl` | The sets as the upload script reads them |
| `verify.sql`, `undo.sql` | Read-only counts; and the way back |

## Upload

Everything the HSK exercise pack's README says about the later steps and undo holds here too, with `--pack news` added to every call of the script.

1. **Meanings first:** upload `data/sense_seeding/zh_news/` as its README says.
2. **Look:** `python scripts/apply_zh_hsk_exercises.py status --pack news` must show 1,771 in the pack. Run `verify.sql`.
3. **Dry run:** `python scripts/apply_zh_hsk_exercises.py write --pack news`. It checks every set with the app's own validators.
4. **Write:** the same with `--apply`. `--level economics`, `--level finance` or `--level data` writes one topic. In all 12,397 `word_assets` rows.
5. Run `verify.sql` again: `pack_sets = 1771`, `pack_rows = 12397`.

Learners see nothing new after this. Embeddings, judging (`judging --pack news --out /tmp/news_judging`), render and audio follow as in the HSK pack.

**Database size.** Stop line 480 MB. The stored sets took the database from 377 to 400 MB, about 13 KB a set and three times the estimate. About
half of that is content files that nothing points at: the app's writer uploads a new file for each row it adds to a meaning, and
`scripts/backfill_word_asset_content.py --orphans` (dry run; `--apply` deletes) clears the old ones. 10,620 of them were from this upload,
and all unused files (11,971) were deleted on 27 December. A later upload leaves new ones.
Rendering is still to come; the estimate for it is 12 to 19 MB. The HSK and work packs use the same room.

That upload wrote one row at a time, about 13 seconds a set, so it was run as five copies of the script's write function over separate sets.
Since 27 December a set's rows are written with one content file, which leaves no unused files and is much less work per set.

The tests themselves are a separate upload (`data/offline_tests/zh-2026-12-25-news/`). Upload the words first, so that the tests' words resolve.

## Checked, and not checked

- All 1,771 sets pass the app's own validators, run offline (`tests/test_apply_zh_hsk_exercises.py`). No judge has run.
- The writer re-read parts of the work and replaced broken sentences and "errors" that were in fact acceptable Chinese. There was no second reader
  and no native speaker.

## Known weaknesses

- The wrong-use sentences (level 6) are written as mistakes a learner could make: a neighbouring word, the wrong part of speech, or a wrong
  collocation. They repeat some frames. Of 10,626, 895 are a request with `请……一下` and 282 open with the weather or the sun; 1,060 of the sets
  have at least one. A learner could come to spot these without knowing the word. About 480 explanations only say that the word does not fit and
  name no better word. No judge has rated any of them.
- A set follows the meaning stored in the app. For a few words that is not the sense the test uses (for example 下水, 开出, 挂牌 and 押).
- Some spot-the-error items built on an added 着 or 过 may be acceptable to some native speakers.
- Level 1 (hear and pick) is left out, as in the work pack.
- One meaning per word.
