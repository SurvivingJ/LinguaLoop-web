# Missing HSK words: meanings for 2657 Chinese words (not uploaded)

Meanings for words on the official HSK 3.0 list (November 2025) that had none in the app: a simple and a standard Chinese definition,
one example sentence, a short and a full English gloss, and the reading. **Nothing in `rows/` is in the database.** Upload it with the
steps below. 175 other words from the same work are already live; do not upload those again.

| Level | Missing on 23 Dec 2026 | Already live | In this pack | Still to write |
|---|---|---|---|---|
| HSK 1 | 25 | 24 | 1 | 0 |
| HSK 2 | 12 | 12 | 0 | 0 |
| HSK 3 | 49 | 49 | 0 | 0 |
| HSK 4 | 90 | 90 | 0 | 0 |
| HSK 5 | 171 | 0 | 171 | 0 |
| HSK 6 | 384 | 0 | 384 | 0 |
| HSK 7 to 9 | 3248 | 0 | 2101 | 1147 |
| Total | 3979 | 175 | 2657 | 1147 |

| File | What it is |
|---|---|
| `rows/*.psv` | The content, one word per line, fields separated by `|`. Edit here, then run `build_upload.py` again |
| `worklist.json` | Generated: input for `scripts/load_vocab_list.py`, which creates the word rows |
| `build_upload.py` | Generates the files above and below from `rows/`. Standard library only, never touches the database |
| `pronunciations.sql` | Generated: the reading of every word, checked against the official list |
| `verify.sql` | Read-only counts, to run before, between and after |
| `undo.sql` | Removes everything this pack added |
| `already_live.psv` | The 175 words loaded on 23 December, before the switch to a pack. For the record only |
| `undo_already_live.sql` | Removes those 175 words as well. Run it only if the owner asks |

## Before you start

- Run from the repository root with the app's Python packages and its usual Supabase service settings in the environment.
- Run `verify.sql`. It must return `pack_words = 0`, `pack_rows = 0` and `already_live_words = 175`. If `pack_words` is above 0,
  someone has started this upload: the steps can be repeated safely, they overwrite the same rows.
- If a word gained a meaning since 23 December, `upload_senses.py` would replace it. The last query in `verify.sql` lists such words; take their
  lines out of `rows/` first, and run `build_upload.py` again.
- The database's stop line is 480 MB. It was at 359 MB on 23 December. This pack adds roughly 19 MB (about 7 KB a word, measured on the
  existing rows), before any exercises. Another pack may use the same room.

## Upload (nothing is written without `--apply`)

Set `P=data/sense_seeding/zh_hsk`.

1. Word rows. Dry run, then the same with `--apply --out $P/vocab_ids.json`. This also stores each word's frequency.
   ```
   python scripts/load_vocab_list.py --input $P/worklist.json --language zh
   python scripts/load_vocab_list.py --input $P/worklist.json --language zh --apply --out $P/vocab_ids.json
   ```
2. Build the batches. It must end with `54 batches of up to 50`.
   ```
   python $P/build_upload.py --vocab-ids $P/vocab_ids.json
   ```
3. Chinese definitions. Run once as it stands (dry run), then again with `--apply` added. Each batch reports how many it wrote, with 0 failed;
   the total is 2657. With `--apply` it also makes one embedding per word with the app's embedding key (well under a cent in all).
   ```
   for f in $P/upload/senses/batch_???.json; do python scripts/upload_senses.py --source-model claude-code:hsk-pack --batch-file $f --senses-file ${f%.json}.senses.json || break; done
   ```
4. English glosses, the same way: dry run, then `--apply`.
   ```
   for f in $P/upload/glosses/batch_???.json; do python scripts/upload_glosses.py --source-model claude-code:hsk-pack --batch-file $f --glosses-file ${f%.json}.glosses.json || break; done
   ```
5. Readings: run `pronunciations.sql` in the Supabase SQL editor. Step 3 guesses each reading by code; this puts in the checked one, which
   matters for words with several readings and for 儿 endings.
6. Traditional forms: `python scripts/backfill_hant_mirrors.py --target lemmas` (dry run), then the same with `--apply`.
7. Run `verify.sql` again: `pack_words = 2657`, `pack_rows = 10628`, `incomplete_words = 0`, `no_reading = 0`.

The meanings show to learners as soon as steps 3 and 4 have run. Words need exercises before they can be practised.

## Checked, and not checked

- Every reading was compared with the official HSK list by script. Tone changes are not stored, as the app expects (不客气 is bù kè qi).
- Every row passes the repo's own `validate()` in `upload_senses.py` and `upload_glosses.py`, run offline. The uploads themselves were not run.
- Every example contains its word. A script checked for empty fields, stray Latin letters and length.
- One writer wrote and reviewed everything. No second reader has seen it.
- One meaning per word, the everyday one. Many words have more. There are no Japanese glosses.

## Undo

Run `undo.sql` before any exercises are uploaded for these words. It stops without changing anything if exercises already point at them.
