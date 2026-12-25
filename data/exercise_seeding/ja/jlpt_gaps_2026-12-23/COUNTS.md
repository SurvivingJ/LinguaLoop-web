# Counts

| Level | Meanings in `meanings.jsonl` | Sets of exercises | of them written for this pack |
|---|---|---|---|
| N5 | 6 | 7 | 7 |
| N4 | 4 | 5 | 5 |
| N3 | 9 | 56 | 56 |
| N2 | 83 | 479 | 138 |
| N1 | 1,878 | 2,185 | 80 |
| All | 1,980 | 2,732 | 286 |

Of the 1,980 meanings, 247 were live on 2026-12-23 and 1,733 are still to be written: 1,712 new words, 7 words the app
has without any meaning, 14 further meanings of words it has.

## What each step must report

If nobody else has added words since 2026-12-23. Other numbers mean something changed: read the "left alone" lines before going on.

| Step | Expected |
|---|---|
| `meanings` (dry run) | `DRY RUN: 1733 meanings would be written (10398 rows)` |
| `verify.sql` before | `loaded_2026_12_23 = 247`, `pack_meanings = 0` |
| `meanings --apply` | `Wrote 1733 meanings (10398 rows)` |
| `verify.sql` after | `pack_meanings = 1733`, `pack_rows = 10398` |
| `exercises` | `'to upload': 2732` (one or two fewer if a set was uploaded by hand meanwhile), 28 batches |
| after the upload | `ja_senses_with_core` up by 2732, `ja_asset_rows` up by 19124 |
