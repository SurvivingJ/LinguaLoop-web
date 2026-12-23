# Counts

| Level | Words | Further meanings | Sets of exercises |
|---|---|---|---|
| N5 | 196 | 341 | 0 |
| N4 | 7 | 15 | 0 |
| All | 203 | 356 | 0 |

## What each step must report

| Step | Expected |
|---|---|
| `meanings` (dry run) | `DRY RUN: 356 meanings would be written (2136 rows)` |
| `verify.sql` before | `pack_meanings = 0` |
| `meanings --apply` | `Wrote 356 meanings (2136 rows)` |
| `verify.sql` after | `pack_meanings = 356`, `pack_rows = 2136` |
| `exercises` | `'to upload': 0`, 0 batches |
| after the upload | `ja_senses_with_core` up by 0, `ja_asset_rows` up by 0 |
