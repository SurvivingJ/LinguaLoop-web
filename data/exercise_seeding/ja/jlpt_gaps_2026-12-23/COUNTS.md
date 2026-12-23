# Counts

| Level | Meanings in `meanings.jsonl` | Sets of exercises | of them written for this pack |
|---|---|---|---|
| N2 | 0 | 341 | 0 |
| N1 | 1,845 | 2,105 | 0 |
| All | 1,845 | 2,446 | 0 |

Of the 1,845 meanings, 247 were live on 2026-12-23 and 1,598 are still to be written: 1,581 new words, 7 words the app
has without any meaning, 10 further meanings of words it has.

## What each step must report

If nobody else has added words since 2026-12-23. Other numbers mean something changed: read the "left alone" lines before going on.

| Step | Expected |
|---|---|
| `meanings` (dry run) | `DRY RUN: 1598 meanings would be written (9588 rows)` |
| `verify.sql` before | `loaded_2026_12_23 = 247`, `pack_meanings = 0` |
| `meanings --apply` | `Wrote 1598 meanings (9588 rows)` |
| `verify.sql` after | `pack_meanings = 1598`, `pack_rows = 9588` |
| `exercises` | `'to upload': 2446` (one or two fewer if a set was uploaded by hand meanwhile), 25 batches |
| after the upload | `ja_senses_with_core` up by 2446, `ja_asset_rows` up by 17122 |
