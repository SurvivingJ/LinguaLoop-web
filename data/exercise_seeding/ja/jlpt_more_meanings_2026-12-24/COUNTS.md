# Counts

| Level | Words | Further meanings | Sets of exercises |
|---|---|---|---|
| N5 | 196 | 341 | 0 |
| N4 | 172 | 276 | 0 |
| N3 | 417 | 615 | 0 |
| N2 | 184 | 239 | 0 |
| N1 | 78 | 95 | 0 |
| All | 1,047 | 1,566 | 0 |

## What each step must report

| Step | Expected |
|---|---|
| `meanings` (dry run) | `DRY RUN: 1566 meanings would be written (9396 rows)` |
| `verify.sql` before | `pack_meanings = 0` |
| `meanings --apply` | `Wrote 1566 meanings (9396 rows)` |
| `verify.sql` after | `pack_meanings = 1566`, `pack_rows = 9396` |
| `exercises` | `'to upload': 0`, 0 batches |
| after the upload | `ja_senses_with_core` up by 0, `ja_asset_rows` up by 0 |
