# Counts

| Level | Words | Further meanings | Sets of exercises |
|---|---|---|---|
| N5 | 196 | 341 | 0 |
| N4 | 172 | 277 | 0 |
| N3 | 326 | 486 | 0 |
| All | 694 | 1,104 | 0 |

## What each step must report

| Step | Expected |
|---|---|
| `meanings` (dry run) | `DRY RUN: 1104 meanings would be written (6624 rows)` |
| `verify.sql` before | `pack_meanings = 0` |
| `meanings --apply` | `Wrote 1104 meanings (6624 rows)` |
| `verify.sql` after | `pack_meanings = 1104`, `pack_rows = 6624` |
| `exercises` | `'to upload': 0`, 0 batches |
| after the upload | `ja_senses_with_core` up by 0, `ja_asset_rows` up by 0 |
