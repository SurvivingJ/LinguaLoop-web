# Counts

| Level | Meanings in `meanings.jsonl` | Sets of exercises | of them written for this pack |
|---|---|---|---|
| N5 | 6 | 0 | 0 |
| N4 | 4 | 0 | 0 |
| N3 | 9 | 47 | 47 |
| N2 | 81 | 398 | 57 |
| N1 | 1,878 | 2,105 | 0 |
| All | 1,978 | 2,550 | 104 |

Of the 1,978 meanings, 247 were live on 2026-12-23 and 1,731 are still to be written: 1,712 new words, 7 words the app
has without any meaning, 12 further meanings of words it has.

## What each step must report

If nobody else has added words since 2026-12-23. Other numbers mean something changed: read the "left alone" lines before going on.

| Step | Expected |
|---|---|
| `meanings` (dry run) | `DRY RUN: 1731 meanings would be written (10386 rows)` |
| `verify.sql` before | `loaded_2026_12_23 = 247`, `pack_meanings = 0` |
| `meanings --apply` | `Wrote 1731 meanings (10386 rows)` |
| `verify.sql` after | `pack_meanings = 1731`, `pack_rows = 10386` |
| `exercises` | `'to upload': 2550` (one or two fewer if a set was uploaded by hand meanwhile), 26 batches |
| after the upload | `ja_senses_with_core` up by 2550, `ja_asset_rows` up by 17850 |
