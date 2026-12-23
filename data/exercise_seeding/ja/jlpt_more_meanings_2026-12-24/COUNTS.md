# Counts

| Level | Words | Further meanings | Sets of exercises |
|---|---|---|---|
| N5 | 196 | 341 | 0 |
| N4 | 172 | 277 | 0 |
| N3 | 215 | 314 | 0 |
| All | 583 | 932 | 0 |

## What each step must report

| Step | Expected |
|---|---|
| `meanings` (dry run) | `DRY RUN: 932 meanings would be written (5592 rows)` |
| `verify.sql` before | `pack_meanings = 0` |
| `meanings --apply` | `Wrote 932 meanings (5592 rows)` |
| `verify.sql` after | `pack_meanings = 932`, `pack_rows = 5592` |
| `exercises` | `'to upload': 0`, 0 batches |
| after the upload | `ja_senses_with_core` up by 0, `ja_asset_rows` up by 0 |
