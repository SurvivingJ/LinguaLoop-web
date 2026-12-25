# Further meanings of common JLPT words

Many common words in the app have only their first meaning: 出る had "go out" but not "leave (a train)" or "attend".
This pack holds further everyday meanings of words on the JLPT lists (N5 to N1), and exercises for them. Nothing in this folder is in the
database yet. JLPT publishes no official list; the words come from the lists in `data/sense_seeding/ja_jlpt/`.

| File | What it is |
|---|---|
| `meanings.jsonl` | One meaning per line: word, reading, part of speech, level, definitions in Japanese, English and Chinese (simple and standard), an example sentence |
| `exercises.jsonl` | One line per set of exercises: the word, the meaning it belongs to, and the key of the set |
| `new_exercises.jsonl` | The sets themselves |
| `COUNTS.md` | Counts per level, and the numbers each step below must report |
| `verify.sql` | Read-only counts, to run before, between and after |
| `undo_meanings.sql` | Removes the meanings this pack added |

## Steps

This pack comes **after** `../jlpt_gaps_2026-12-23/`; the two do not depend on each other. The steps are the same as in that folder's README, with
`--pack jlpt_more_meanings_2026-12-24` on every call of the script. Nothing is written without `--apply`.

1. **Look.** `python scripts/apply_ja_jlpt_pack.py status --pack jlpt_more_meanings_2026-12-24`, and run `verify.sql`. Compare with `COUNTS.md`.
2. **Meanings, dry run.** `python scripts/apply_ja_jlpt_pack.py meanings --pack jlpt_more_meanings_2026-12-24`
3. **Meanings, write.** The same with `--apply`. Each goes in after the word's last meaning (the next `sense_rank`); the first meaning stays
   first. If it stops halfway, run it again.
4. **Embeddings.** `python -m scripts.backfill_sense_embeddings --language 3`, then with `--apply` (needs the embedding key).
5. **Exercise batches.** `python scripts/apply_ja_jlpt_pack.py exercises --pack jlpt_more_meanings_2026-12-24 --out /tmp/jlpt_more`
6. **Upload each batch** as in step 6 of the other README, with `/tmp/jlpt_more` as the folder. Keep `--no-render`.
7. Run `verify.sql` again.

Judging, render and audio follow as for the other pack, and cost money: ask the owner first. The owner's stop line for the database is **480 MB**
(it was at 361 MB on 2026-12-23, before either Japanese pack was uploaded).

## Undo

`undo_meanings.sql` removes the meanings this pack added, and stops if exercises already point at them.

## Known limits

- One writer, no second reader. The judging step is the first second opinion.
- A few words in the app carry a first meaning that does not fit their spelling (飴 says "rain" next to "candy"). This pack does not change them.
