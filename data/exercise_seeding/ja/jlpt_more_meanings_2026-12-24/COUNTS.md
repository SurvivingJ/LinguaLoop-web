# Counts

| Level | Words | Further meanings | Sets of exercises |
|---|---|---|---|
| N5 | 196 | 341 | 0 |
| N4 | 172 | 277 | 0 |
| N3 | 417 | 615 | 0 |
| N2 | 99 | 133 | 0 |
| All | 884 | 1,366 | 0 |

## What each step must report

| Step | Expected |
|---|---|
| `meanings` (dry run) | `DRY RUN: 1366 meanings would be written (8196 rows)` |
| `verify.sql` before | `pack_meanings = 0` |
| `meanings --apply` | `Wrote 1366 meanings (8196 rows)` |
| `verify.sql` after | `pack_meanings = 1366`, `pack_rows = 8196` |
| `exercises` | `'to upload': 0`, 0 batches |
| after the upload | `ja_senses_with_core` up by 0, `ja_asset_rows` up by 0 |
